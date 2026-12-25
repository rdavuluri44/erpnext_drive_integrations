"""The send-only token (BG-1b; owner, 6 December 2026): the real `custom_hr.send_token`, `custom_hr.presence`,
`custom_hr.kill_switch`, `custom_hr.request_log`, `portal.sso` and `portal.mobile`, on the fake site of
`test_presence_gates` (a temporary sign-in registry, the sign-in service mocked) with a small store for the
`Phone Send Token` records.

These checks fail if a send-only token can be had from anything but the key phone's own app sign-in (a tablet, a
laptop signed in by QR code, an Apple sign-in, the phone's browser session); if it is kept in plain text; if it is
accepted by any call but the few that send what the phone already made, or with another sign-in beside it; if it
can verify, approve or pay, take an online check-in, a checker's decision on a task, or read the answer of a call it
may not send; if it outlives its expiry, a replacement, a revoke, the sign-out of the phone sign-in it came from, a
disabled user, a suspended key, the end of every session, the kill switch or a new phone key; or if its use and its
end are not written down.
"""
import ast
import datetime
import hashlib
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.custom_hr import (app_settings, kill_switch, late_save, presence, request_log,  # noqa: E402
                                                  send_token, signin_service)
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

fake = gates.fake
Bag = gates.Bag
APP = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations'
P = 'erpnext_drive_integrations.'


class Doc(Bag):
    def insert(self, **_):
        Store.current.insert(self)
        return self


class Store:
    """The records of `Phone Send Token`, the Activity Log and the user's `enabled`, over the fake database."""
    current = None
    employees = ()   # the statuses of the person's Employee records, as saved

    def __init__(self):
        self.rows, self.log, self.enabled, self.app_requests = {}, [], {}, {}
        self.original_get_value = fake.db.get_value
        self.original_set_value = fake.db.set_value
        Store.current = self

    def insert(self, doc):
        if doc['doctype'] == send_token.DOCTYPE:
            assert doc.flags.field_service
            doc['name'] = f'PST-{len(self.rows) + 1}'
            self.rows[doc['name']] = dict(doc)
        elif doc['doctype'] == 'Activity Log':
            self.log.append(doc['subject'])

    def get_doc(self, *args, **_):
        doc = Doc(args[0])
        doc.flags = Bag()
        return doc

    def get_value(self, doctype, filters=None, field=None, as_dict=False, **kw):
        if doctype == send_token.DOCTYPE:
            if isinstance(filters, str):
                return self.rows.get(filters, {}).get(field)
            for row in self.rows.values():
                if all(row.get(k) == v for k, v in filters.items()):
                    return Bag({f: row.get(f) for f in field}) if as_dict else row.get(field)
            return None
        if doctype == 'User' and field == 'enabled':
            return self.enabled.get(filters, 1)
        if doctype == request_log.LOG:
            found = self.app_requests.get((filters.get('request_id'), filters.get('user')))
            return Bag(found) if found else None
        return self.original_get_value(doctype, filters, field, as_dict=as_dict, **kw)

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        if doctype == send_token.DOCTYPE:
            self.rows[name].update(field if isinstance(field, dict) else {field: value})
            return
        return self.original_set_value(doctype, name, field, value, update_modified=update_modified)

    def get_all(self, doctype, filters=None, pluck=None, **kw):
        if doctype == send_token.DOCTYPE:
            out = []
            for name, row in self.rows.items():
                ok = True
                for key, wanted in (filters or {}).items():
                    if isinstance(wanted, list) and wanted[0] == '<=':
                        ok = ok and row.get(key) <= wanted[1]
                    else:
                        ok = ok and row.get(key) == wanted
                if ok:
                    out.append(row.get(pluck) if pluck and pluck != 'name' else name)
            return out
        if doctype == 'OAuth Bearer Token':
            return [n for n, t in fake.db.tokens.items()
                    if t['status'] == 'Active' and t['user'] == filters['user']]
        if doctype == 'Employee':
            return list(self.employees)
        return []


class SendToken(gates.Site):
    def setUp(self):
        super().setUp()
        self.store = Store()
        self.key = {'spki': 'KEY-ONE'}
        self.alerts = []
        patches = [
            mock.patch.object(fake, 'get_doc', side_effect=self.store.get_doc),
            mock.patch.object(fake, 'get_all', side_effect=self.store.get_all),
            mock.patch.object(fake.db, 'get_value', side_effect=self.store.get_value),
            mock.patch.object(fake.db, 'set_value', side_effect=self.store.set_value),
            mock.patch.object(fake, 'set_user', create=True, side_effect=self.set_user),
            mock.patch.object(fake, 'get_hooks', create=True, side_effect=lambda name: {}),
            mock.patch.object(mobile, 'clients', return_value=frozenset({'app'})),
            mock.patch.object(late_save, 'max_days', return_value=7),
            mock.patch.object(signin_service, 'phone_public_key', side_effect=lambda u: self.key),
            mock.patch.object(app_settings, 'alert', side_effect=lambda *a, **k: self.alerts.append(a)),
            mock.patch.object(signin_service, 'end_other_sessions', side_effect=lambda u, r=None: None),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.signed_in_app()

    # ---------- the phone app's sign-in ----------
    def set_user(self, user):
        fake.session = Bag(user=user, sid=user)
        fake.local.form_dict = Bag()  # as Frappe's set_user does

    def signed_in_app(self, device='phone', user='pm@x', token='t-phone', browser='b-phone'):
        """The phone app's sign-in: a browser sign-in in the registry, and the app's token bound to it."""
        with sso.registry() as db:
            db.execute('INSERT OR REPLACE INTO browsers(id,user,revoked,created) VALUES(?,?,0,?)',
                       (browser, user, int(time.time())))
            db.execute('''INSERT OR REPLACE INTO mobile_tokens (hash,refresh_hash,site,client,user,browser,oidc_sid,
                created,signed_in,device,last_seen) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                       (mobile.digest(token), mobile.digest('r-' + token), 'site1', 'app', user, browser,
                        'oidc-' + browser, int(time.time()), int(time.time()), device, int(time.time())))
        fake.db.tokens[token] = {'status': 'Active', 'user': user, 'client': 'app'}

    def app_request(self, token='t-phone', user='pm@x'):
        """A request of the phone app, signed in with its token (portal.mobile.validate has checked it)."""
        self.forget_device()
        fake.session = Bag(user=user, sid='native')
        fake.local.headers = {'Authorization': 'Bearer ' + token}
        with sso.registry() as db:
            fake.local.cloud_native_binding = db.execute('SELECT * FROM mobile_tokens WHERE hash=?',
                                                         (mobile.digest(token),)).fetchone()

    def issued(self, **kw):
        self.app_request(**kw)
        return send_token.issue()

    def send(self, raw, method='custom_hr.api.phone_heartbeat', extra=None):
        """A request while the phone is locked: no cookie, no Authorization, only the send-only token."""
        self.forget_device()
        if hasattr(fake.local, send_token.LOCAL):
            delattr(fake.local, send_token.LOCAL)
        fake.session = Bag(user='Guest', sid='Guest')
        fake.local.headers = {send_token.HEADER: raw, **(extra or {})}
        fake.local.request = types.SimpleNamespace(path='/api/method/' + (P + method if method else ''),
                                                   method='POST')
        fake.local.form_dict = Bag(request_id='abc')
        fake.local.response = {}
        send_token.authenticate()
        return fake.session.user

    def refused_send(self, code, raw, method='custom_hr.api.phone_heartbeat', extra=None):
        fake.local.response = {}
        with self.assertRaises(Exception):
            self.send(raw, method, extra)
        self.assertEqual(fake.local.response.get('code'), code, method)
        self.assertEqual(fake.session.user, 'Guest')
        self.assertIsNone(send_token.current())

    def row(self, name='PST-1'):
        return self.store.rows[name]


class Issue(SendToken):
    def test_the_key_phone_gets_a_token_and_only_its_digest_is_kept(self):
        answer = self.issued()
        raw = answer['token']
        self.assertGreaterEqual(len(raw), 43)  # 32 random bytes
        self.assertEqual(answer['header'], 'X-Unformat-Send-Token')
        self.assertEqual(answer['max_days'], 7)
        self.assertIn('self_check_in', answer['calls'])
        self.assertIn('team_tasks.act', answer['calls'])
        row = self.row()
        self.assertEqual(row['token_hash'], hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual((row['user'], row['device'], row['status']), ('pm@x', 'phone', 'Live'))
        self.assertEqual(row['expires_at'], gates.NOW[0] + datetime.timedelta(days=7))
        # Never the token, nor the browser or the session it came from.
        for value in row.values():
            self.assertNotIn(raw, str(value))
            self.assertNotIn('b-phone', str(value))
            self.assertNotIn('oidc-', str(value))
        self.assertNotIn(raw, str(self.store.log))
        self.assertEqual(len(self.store.log), 1)
        self.assertTrue(self.store.log[0].startswith('send-token: issued'))

    def test_the_lifetime_follows_the_setting(self):
        with mock.patch.object(late_save, 'max_days', return_value=3):
            answer = self.issued()
        self.assertEqual(self.row()['expires_at'], gates.NOW[0] + datetime.timedelta(days=3))
        self.assertEqual(answer['max_days'], 3)

    def test_never_past_the_phone_sign_ins_own_maximum_age(self):
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET signed_in=?', (int(time.time()) - 28 * mobile.DAY,))
        self.issued()
        self.assertLess(self.row()['expires_at'], gates.NOW[0] + datetime.timedelta(days=3))

    def test_a_tablet_a_laptop_or_an_apple_sign_in_cannot_issue(self):
        for device in ('tablet', 'qr', 'apple', None):
            self.signed_in_app(device=device, token=f't-{device}', browser=f'b-{device}')
            self.app_request(token=f't-{device}')
            self.refused('phone_only', send_token.issue)
        self.assertEqual(self.store.rows, {})

    def test_the_phones_browser_session_cannot_issue(self):
        self.sign_in('phone')  # a cookie session of the phone, not the app's own sign-in
        self.refused('phone_only', send_token.issue)
        self.assertEqual(self.store.rows, {})

    def test_a_suspended_person_cannot_issue(self):
        with mock.patch.object(presence, 'suspended', return_value=True):
            self.app_request()
            self.refused('key_suspended', send_token.issue)

    def test_no_key_check_no_token(self):
        self.app_request()
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.refused('key_check_unavailable', send_token.issue)
        self.assertEqual(self.store.rows, {})

    def test_one_live_token_per_person_issuing_again_replaces_it(self):
        first = self.issued()['token']
        second = self.issued()['token']
        self.assertNotEqual(first, second)
        self.assertEqual((self.row('PST-1')['status'], self.row('PST-1')['end_reason']), ('Ended', 'replaced'))
        self.assertEqual(self.row('PST-2')['status'], 'Live')
        self.refused_send('send_token_invalid', first)
        self.assertEqual(self.send(second), 'pm@x')


class Use(SendToken):
    def test_each_allowed_call_accepts_it_and_runs_as_the_person(self):
        raw = self.issued()['token']
        for path in send_token.CALLS:
            method = path.split(P, 1)[1]
            self.assertEqual(self.send(raw, method), 'pm@x', method)
            self.assertEqual(send_token.current()['user'], 'pm@x')
            self.assertEqual(fake.local.form_dict, Bag(request_id='abc'))  # the call's arguments survive set_user
            self.assertEqual(presence.request_device(), 'phone')
        self.assertIsNotNone(self.row()['last_used_at'])

    def test_the_heartbeat_works_from_the_locked_phone(self):
        raw = self.issued()['token']
        self.send(raw)
        with mock.patch.object(presence, 'note_phone', return_value='203.0.113.7'):
            self.assertIn('rule_on', presence.heartbeat())

    def test_every_other_mobile_call_refuses_it(self):
        raw = self.issued()['token']
        from erpnext_drive_integrations.custom_hr import contract
        others = []
        for module in contract.MODULES + ('custom_hr/presence.py', 'custom_hr/site_boundary_service.py',
                                          'portal/mobile.py', 'portal/sso.py'):
            tree = ast.parse((APP / module).read_text(encoding='utf-8'))
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and any('whitelist' in ast.unparse(d) for d in node.decorator_list):
                    path = P + module[:-3].replace('/', '.') + '.' + node.name
                    if path not in send_token.CALLS:
                        others.append(path.split(P, 1)[1])
        self.assertIn('custom_hr.api.bootstrap', others)
        self.assertIn('custom_hr.api.presence_incident_decide', others)
        self.assertIn('custom_hr.api.send_token_issue', others)
        self.assertGreater(len(others), 50)
        for method in others:
            self.refused_send('send_only', raw, method)

    def test_frappes_own_routes_and_pages_refuse_it(self):
        raw = self.issued()['token']
        for path in ('/api/method/frappe.client.get_list', '/api/method/run_doc_method', '/api/resource/User',
                     '/api/v2/document/User/pm@x', '/app/user', '/', '/api/method/frappe.auth.get_logged_user'):
            fake.local.response = {}
            self.forget_device()
            fake.session = Bag(user='Guest', sid='Guest')
            fake.local.headers = {send_token.HEADER: raw}
            fake.local.request = types.SimpleNamespace(path=path, method='GET')
            fake.local.form_dict = Bag()
            with self.assertRaises(Exception):
                send_token.authenticate()
            self.assertEqual(fake.local.response.get('code'), 'send_only', path)
            self.assertEqual(fake.session.user, 'Guest')

    def test_the_v1_and_v2_forms_of_an_allowed_call_work(self):
        raw = self.issued()['token']
        for prefix in ('/api/v1/method/', '/api/v2/method/'):
            self.forget_device()
            fake.session = Bag(user='Guest', sid='Guest')
            fake.local.headers = {send_token.HEADER: raw}
            fake.local.request = types.SimpleNamespace(path=prefix + P + 'custom_hr.face_api.face_sync', method='POST')
            fake.local.form_dict = Bag()
            send_token.authenticate()
            self.assertEqual(fake.session.user, 'pm@x')

    def test_an_overridden_allowed_call_refuses_it(self):
        raw = self.issued()['token']
        hooks = {'override_whitelisted_methods': {P + 'custom_hr.api.phone_heartbeat': 'somewhere.else'}}
        with mock.patch.object(fake, 'get_hooks', side_effect=lambda name: hooks.get(name, {})):
            self.refused_send('send_only', raw)

    def test_never_beside_another_sign_in(self):
        raw = self.issued()['token']
        self.refused_send('send_only', raw, extra={'Authorization': 'Bearer t-phone'})
        self.refused_send('send_only', raw, extra={'Authorization': 'token key:secret'})
        # A cookie session beside it (Frappe signed the cookie in first).
        fake.local.response = {}
        fake.session = Bag(user='pm@x', sid='cookie')
        fake.local.headers = {send_token.HEADER: raw}
        fake.local.request = types.SimpleNamespace(path='/api/method/' + P + 'custom_hr.api.phone_heartbeat',
                                                   method='POST')
        with self.assertRaises(Exception):
            send_token.authenticate()
        self.assertEqual(fake.local.response.get('code'), 'send_only')

    def test_it_is_no_oauth_token_and_no_session(self):
        raw = self.issued()['token']
        # The token is unknown to Frappe's OAuth tokens and to the phone app's token bindings.
        self.assertNotIn(raw, fake.db.tokens)
        with sso.registry() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM mobile_tokens WHERE hash=?', (mobile.digest(raw),)).fetchone())
        # Sent as a bearer token it is not taken as the send-only token either: no header, nothing happens here.
        self.forget_device()
        fake.session = Bag(user='Guest', sid='Guest')
        fake.local.headers = {'Authorization': 'Bearer ' + raw}
        send_token.authenticate()
        self.assertEqual(fake.session.user, 'Guest')
        self.assertIsNone(send_token.current())

    def test_an_unknown_or_overlong_token_is_refused(self):
        self.issued()
        self.refused_send('send_token_invalid', 'not-a-token')
        self.refused_send('send_token_invalid', 'x' * 5000)

    def test_no_header_changes_nothing(self):
        self.issued()
        fake.session = Bag(user='Guest', sid='Guest')
        fake.local.headers = {}
        send_token.authenticate()
        self.assertEqual(fake.session.user, 'Guest')


class WhatItMayDo(SendToken):
    def setUp(self):
        super().setUp()
        self.raw = self.issued()['token']
        self.send(self.raw, 'custom_hr.api.self_check_in')

    def test_verify_approve_and_pay_refuse_it(self):
        for action in ('verify', 'approve', 'pay'):
            fake.local.p172_passed = set()
            self.refused('send_only', presence.guard, action)

    def test_a_submit_follows_the_usual_rules(self):
        presence.guard('submit')

    def test_only_an_offline_check_in(self):
        send_token.check_offline_check_in({'offline': True, 'request_id': 'x'})
        self.refused('send_only', send_token.check_offline_check_in, {'offline': False})
        self.refused('send_only', send_token.check_offline_check_in, {})
        self.refused('send_only', send_token.check_offline_check_in, 'not a payload')

    def test_only_an_offline_check_out(self):
        # BG-S1: as the offline check-in; an online check-out needs the normal session.
        send_token.check_offline_check_out({'offline': True, 'request_id': 'x'})
        self.refused('send_only', send_token.check_offline_check_out, {'offline': False})
        self.refused('send_only', send_token.check_offline_check_out, {})
        self.refused('send_only', send_token.check_offline_check_out, 'not a payload')
        self.assertIn(P + 'custom_hr.api.self_check_out', send_token.CALLS)
        self.assertIn('self_check_out', send_token.call_names())

    def test_only_the_persons_own_steps_on_a_task(self):
        # BG-S4: start, wait and done only; every other action of the rules, and any added later, refuses it.
        from erpnext_drive_integrations.team_tasks import rules as task_rules
        for action in list(task_rules.ACTIONS) + ['anything_new']:
            self.assertEqual(send_token.task_action_allowed(action), action in ('start', 'wait', 'done'), action)
        self.assertTrue(send_token.task_add_allowed('pm@x'))
        self.assertFalse(send_token.task_add_allowed('hr@x'), 'a task for someone else')
        self.assertFalse(send_token.task_add_allowed(None), 'an unassigned task')
        self.assertFalse(send_token.task_add_allowed('pm@x', '!room:x', '$event'), 'a task from a chat message')

    def late(self, call, document, kind=None, private=None, content=None):
        signed, signature = gates.signed(private or self.private, kind or presence.rules.LATE_KINDS[call], document)
        return send_token.late_signature_problem(call, content if content is not None else document, signed,
                                                 signature)

    def test_each_late_save_is_signed_by_the_phone_key_with_its_own_prefix(self):
        # BG-S6: the same key and the same verification as the offline check-in, a prefix per call.
        self.private, self.key = gates.key_pair()
        kinds = presence.rules.LATE_KINDS
        self.assertEqual(sorted(kinds), ['self_check_out', 'self_correct', 'team_tasks.act', 'team_tasks.add'])
        self.assertEqual(len(set(kinds.values()) | {presence.rules.CHECK_IN, presence.rules.HEARTBEAT}), 6)
        self.assertEqual(presence.rules.message(kinds['self_correct'], b'{}'), b'unformat-late-self-correct-v1\n{}')
        content = {'name': 'FAE-1', 'remarks': 'here', 'request_id': 'r' * 20, 'made_at': '2026-12-05T10:00:00',
                   'user': 'pm@x', 'photo_sha256': None}
        self.assertIsNone(self.late('self_correct', content))
        self.assertEqual(self.late('self_correct', content, kind=presence.rules.CHECK_IN)[0], 'signature_invalid')
        self.assertEqual(self.late('self_correct', content, kind=kinds['team_tasks.act'])[0], 'signature_invalid')
        self.assertEqual(self.late('self_correct', content, private=gates.key_pair()[0])[0], 'signature_invalid')
        self.assertEqual(self.late('self_correct', dict(content, remarks='other'), content=content)[0],
                         'signature_mismatch')
        self.assertEqual(send_token.late_signature_problem('self_correct', content, None, None)[0],
                         'signature_needed')
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.assertEqual(self.late('self_correct', content)[0], 'key_check_unavailable')
        # Without the token: never asked.
        delattr(fake.local, send_token.LOCAL)
        self.assertIsNone(send_token.late_signature_problem('self_correct', content, None, None))

    def test_a_receiver_phone_hands_over_and_checks_in_while_locked(self):
        # RV-S1: the receiver's two calls; who is a receiver is still decided by number_check._receiver.
        raw = self.raw
        for method in ('phone_app.api.number_check_receive', 'phone_app.api.number_check_receiver_beat'):
            self.assertIn(P + method, send_token.CALLS)
            self.assertEqual(self.send(raw, method), 'pm@x', method)
            self.assertEqual(presence.request_device(), 'phone')
        self.assertIn('number_check_receive', send_token.call_names())
        self.refused_send('send_only', raw, 'phone_app.api.number_check_receiver_test')
        # P297: the locked phone reads what waits (count and marks only, notifications/api.py), never the app home.
        self.assertEqual(self.send(raw, 'notifications.api.waiting'), 'pm@x')
        self.refused_send('send_only', raw, 'phone_app.api.app_home')
        self.refused_send('send_only', raw, 'phone_app.api.number_check_receiver_add')
        # Option A: the receiver phone's device key is registered with the full session only.
        self.refused_send('send_only', raw, 'phone_app.api.number_check_receiver_key_challenge')
        self.refused_send('send_only', raw, 'phone_app.api.number_check_receiver_key_register')
        self.assertIn('number_check_receive', send_token.LOGGED, 'its request IDs answer request_status')

    def test_request_status_only_for_the_calls_it_may_send(self):
        self.store.app_requests[('a' * 20, 'pm@x')] = {'method': 'approval_decide', 'creation': 'x',
                                                        'reference_name': None, 'outcome': '{}'}
        self.store.app_requests[('b' * 20, 'pm@x')] = {'method': 'self_check_in', 'creation': 'x',
                                                        'reference_name': None, 'outcome': '{"ok": 1}'}
        with mock.patch.object(request_log, 'keep_days', return_value=90):
            self.refused('send_only', request_log.status, 'a' * 20)
            answer = request_log.status('b' * 20)
        self.assertTrue(answer['received'])
        # Another person's ID is not found, as before.
        self.store.app_requests[('c' * 20, 'hr@x')] = {'method': 'self_check_in', 'creation': 'x',
                                                        'reference_name': None, 'outcome': '{}'}
        with mock.patch.object(request_log, 'keep_days', return_value=90):
            self.assertFalse(request_log.status('c' * 20)['received'])

    def test_without_the_token_nothing_changes(self):
        delattr(fake.local, send_token.LOCAL)
        send_token.check_offline_check_in({'offline': False})
        send_token.check_offline_check_out({'offline': False})
        self.assertTrue(send_token.task_action_allowed('confirm'))
        self.assertTrue(send_token.task_add_allowed('hr@x', '!room:x', '$event'))
        send_token.check_logged_call('approval_decide')

    def test_it_cannot_issue_another(self):
        self.refused('send_only', send_token.issue)


class WhatEndsIt(SendToken):
    def setUp(self):
        super().setUp()
        self.raw = self.issued()['token']

    def ended(self, why):
        self.refused_send('send_token_invalid', self.raw)
        self.assertEqual((self.row()['status'], self.row()['end_reason']), ('Ended', why))
        self.assertIn(f'send-token: ended ({why})', self.store.log)

    def test_expiry(self):
        gates.NOW[0] += datetime.timedelta(days=7)
        self.ended('expired')

    def test_the_hourly_job_marks_expired_ones(self):
        gates.NOW[0] += datetime.timedelta(days=8)
        self.assertEqual(send_token.expire_job(), 1)
        self.assertEqual(self.row()['end_reason'], 'expired')

    def test_the_apps_revoke(self):
        self.app_request()
        self.assertEqual(send_token.revoke(), {'ended': 1})
        self.ended('revoked')

    def test_a_revoke_under_the_token_itself(self):
        self.send(self.raw, 'custom_hr.api.send_token_revoke')
        self.assertEqual(send_token.revoke(), {'ended': 1})
        self.ended('revoked')

    def test_the_apps_sign_out(self):
        # The app signs out: Frappe revokes its token (revoke_token).
        fake.db.tokens['t-phone']['status'] = 'Revoked'
        self.ended('signed_out')

    def test_the_phone_sign_in_ended_at_the_sign_in_service(self):
        with sso.registry() as db:
            db.execute('INSERT INTO revoked_oidc VALUES(?,?)', ('oidc-b-phone', 1))
        self.ended('signed_out')

    def test_a_refresh_keeps_it(self):
        # A refresh: the old token is revoked, a new one bound to the same sign-in takes its place.
        fake.db.tokens['t-phone']['status'] = 'Revoked'
        self.signed_in_app(token='t-phone-2')
        self.assertEqual(self.send(self.raw), 'pm@x')

    def test_another_sign_in_of_the_person_does_not_keep_it(self):
        fake.db.tokens['t-phone']['status'] = 'Revoked'
        self.signed_in_app(token='t-other', browser='b-other')  # a new sign-in (a new browser sign-in)
        self.ended('signed_out')

    def test_the_sign_in_reaching_its_maximum_age(self):
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET signed_in=?', (int(time.time()) - 31 * mobile.DAY,))
        self.ended('signed_out')

    def test_a_disabled_user(self):
        self.store.enabled['pm@x'] = 0
        self.ended('user_disabled')

    def test_disabling_the_user_or_the_employee_ends_it_at_once(self):
        send_token.user_changed(Bag(name='pm@x', enabled=1))
        self.assertEqual(self.row()['status'], 'Live')
        def saved(before, **now):
            send_token.employee_changed(Bag(now, get_doc_before_save=lambda: before))
        saved(Bag(user_id='pm@x'), user_id='pm@x', status='Active')
        self.assertEqual(self.row()['status'], 'Live')
        saved(None, user_id='pm@x', status='Left')   # a new record
        self.assertEqual(self.row()['end_reason'], 'user_disabled')
        self.refused_send('send_token_invalid', self.raw)

    def test_an_employee_set_to_left_and_taken_off_the_user_in_one_save_ends_it_too(self):
        # Security review of the P241 follow-up, 7: `user_id` is empty by the time of on_update.
        with mock.patch('erpnext_drive_integrations.private_network.phone.remove_nodes_later') as nodes:
            send_token.employee_changed(Bag(user_id=None, status='Left',
                                            get_doc_before_save=lambda: Bag(user_id='pm@x', status='Active')))
        nodes.assert_called_once_with('pm@x', 'user_disabled')
        self.assertEqual(self.row()['end_reason'], 'user_disabled')

    def test_tidying_an_old_left_record_ends_nobody_with_another_active_employee(self):
        # Third review, S2: the person was hired again; HR takes the user off the old record.
        old = dict(user_id=None, status='Left', get_doc_before_save=lambda: Bag(user_id='pm@x', status='Left'))
        with mock.patch('erpnext_drive_integrations.private_network.phone.remove_nodes_later') as nodes:
            self.store.employees = ('Active',)
            send_token.employee_changed(Bag(old))
            send_token.employee_changed(Bag(old, user_id='pm@x'))
            nodes.assert_not_called()
            self.assertEqual(self.row()['status'], 'Live')
            self.store.employees = ('Left', 'Inactive')
            send_token.employee_changed(Bag(old))
            nodes.assert_called_once_with('pm@x', 'user_disabled')
        self.assertEqual(self.row()['end_reason'], 'user_disabled')

    def test_a_user_left_without_an_employee_record_may_have_to_leave_the_private_network(self):
        # Owner, 23 December 2026 (P241). The send-only token is not touched.
        with mock.patch('erpnext_drive_integrations.private_network.phone.record_changed') as changed:
            def saved(before, **now):
                changed.reset_mock()
                send_token.employee_changed(Bag(now, get_doc_before_save=lambda: before))
                return [c.args for c in changed.call_args_list]
            self.assertEqual(saved(Bag(user_id='pm@x'), user_id=None, status='Active'), [('pm@x',)])
            self.assertEqual(saved(Bag(user_id='pm@x'), user_id='hr@x', status='Active'), [('pm@x',)])
            self.assertEqual(saved(Bag(user_id='pm@x'), user_id='pm@x', status='Active'), [])
            self.assertEqual(saved(None, user_id='pm@x', status='Active'), [])
            changed.reset_mock()
            send_token.employee_deleted(Bag(user_id='pm@x'))
            send_token.user_changed(Bag(name='pm@x', enabled=1))   # a role taken off the user
            self.assertEqual([c.args for c in changed.call_args_list], [('pm@x',)] * 2)
        self.assertEqual(self.row()['status'], 'Live')
        from erpnext_drive_integrations.custom_hr import presence_hooks
        self.assertEqual(presence_hooks.doc_events['Employee']['after_delete'], send_token.__name__ + '.employee_deleted')

    def test_the_look_at_the_record_is_done_by_a_job_after_the_commit(self):
        # Review of 5438d1448, 1: `employee_changed` through the real `record_changed`, its job and the real roles.
        from erpnext_drive_integrations.custom_hr import access
        from erpnext_drive_integrations.private_network import phone
        looks, cleared, roles = [], [], ['Employee']
        row = {'name': '17 x', 'key_id': '17', 'made_at': 'x', 'phone_key': 'f'}
        service = mock.Mock(return_value=(['5'], None, False))
        for patch in (mock.patch.object(phone, 'frappe', fake), mock.patch.object(access, 'frappe', fake),
                      mock.patch.object(phone, '_has_keys', side_effect=lambda user: user == 'pm@x'),
                      mock.patch.object(phone, '_rows_of', return_value=[row]), mock.patch.object(phone, '_mark'),
                      mock.patch.object(phone, '_remover'), mock.patch.object(phone, '_remove', service),
                      mock.patch.object(fake, 'conf', {}, create=True),
                      mock.patch.object(fake, 'clear_cache', lambda user: cleared.append(user), create=True),
                      mock.patch.object(fake, 'get_roles', lambda user=None: list(roles), create=True),
                      mock.patch.object(fake.db, 'after_commit', Bag(add=looks.append), create=True)):
            patch.start()
            self.addCleanup(patch.stop)

        def saved():
            send_token.employee_changed(Bag(user_id=None, status='Active',
                                            get_doc_before_save=lambda: Bag(user_id='pm@x', status='Active')))
        self.store.employees = ()
        saved()
        self.assertEqual((len(looks), service.called), (1, False), 'nothing decided inside the save')
        self.store.employees = ('Active',)   # named by another record before the commit
        looks.pop()()
        self.assertEqual((cleared, service.called), (['pm@x'], False))
        self.store.employees = ()
        roles.append('HR User')
        saved()
        looks.pop()()
        self.assertFalse(service.called)
        roles.pop()
        saved()
        looks.pop()()
        self.assertEqual(service.call_args.args[1:3], ('pm@x', 'employee_record_check'))
        self.assertEqual(self.row()['status'], 'Live', 'the send-only token stays')

    def test_a_suspended_key(self):
        with mock.patch.object(presence, 'suspended', return_value=True):
            self.ended('key_suspended')

    def test_every_session_ended(self):
        # A suspension, an away-today incident and the admin's block all end every session this way.
        presence.end_all_sessions('pm@x')
        self.ended('sessions_ended')

    def test_a_suspended_person_on_any_request(self):
        fake.db.incidents['INC-1'] = gates.Incident(user='pm@x', state='Suspended', day='2026-12-02')
        presence.forget_suspended('pm@x')  # HR's decision forgets the cached answer
        self.app_request()
        self.refused('key_suspended', presence.check_request)
        self.ended('sessions_ended')

    def test_the_kill_switch(self):
        fake.local.headers = {}
        self.sign_in('phone', sid='phone-cookie')
        kill_switch.end()
        self.ended('kill_switch')

    def test_a_new_phone_key(self):
        self.key = {'spki': 'KEY-TWO'}
        self.ended('rekeyed')

    def test_the_persons_phone_nodes_go_with_a_suspension_a_deactivation_and_a_new_key(self):
        # P241 (3d): the private network's phone nodes; a plain revoke or an expiry leaves them (the app leaves itself).
        # Not the kill switch: it is pressed on the key phone, the only phone with a node (review of #360).
        from erpnext_drive_integrations.private_network import phone
        with mock.patch.object(phone, 'remove_nodes_later') as remove:
            for why in ('sessions_ended', 'user_disabled', 'kill_switch', 'rekeyed', 'key_suspended', 'revoked',
                        'expired', 'replaced'):
                send_token.end('pm@x', why)
        self.assertEqual([c.args for c in remove.call_args_list], [('pm@x', w) for w in (
            'sessions_ended', 'user_disabled', 'rekeyed', 'key_suspended')])

    def test_a_sign_in_service_that_cannot_say_refuses_without_ending(self):
        with mock.patch.object(signin_service, 'phone_public_key', side_effect=signin_service.Unavailable('down')):
            self.refused_send('key_check_unavailable', self.raw)
        self.assertEqual(self.row()['status'], 'Live')
        self.assertEqual(self.send(self.raw), 'pm@x')

    def test_an_end_is_kept_although_the_request_is_refused(self):
        # Written by a job queued whatever the request does (the fake runs it at once), never by a commit here.
        commits = fake.db.commits
        gates.NOW[0] += datetime.timedelta(days=8)
        self.refused_send('send_token_invalid', self.raw)
        self.assertIn('end_job', gates.JOBS)
        self.assertEqual(fake.db.commits, commits)
        self.assertEqual(send_token.end_job('PST-1', 'pm@x', 'expired'), 0)  # once

    def test_a_silent_key_phone_with_a_live_token_is_woken_once_to_send(self):
        # BG-S9 (10 December 2026): one content-free, high-priority `send_wake` per silence.
        from erpnext_drive_integrations.mobile_push import rules as push_rules
        from erpnext_drive_integrations.notifications import service
        woken = []
        sender = types.SimpleNamespace(deliver=lambda users, kind, *more: woken.append((list(users), kind, more)) or 1)
        self.assertEqual(self.row()['status'], 'Live')

        def beat(at):
            with sso.registry() as db:
                db.execute('INSERT OR REPLACE INTO phone_beats(site,user,address,network,at) VALUES(?,?,?,?,?)',
                           ('site1', 'pm@x', '198.51.100.7', '', at))
        with mock.patch.object(service, '_sender', return_value=sender):
            beat(int(time.time()) - 10 * 60)
            self.assertEqual(send_token.wake_job(), 0, 'heard ten minutes ago')
            beat(int(time.time()) - 31 * 60)
            self.assertEqual(send_token.wake_job(), 1)
            self.assertEqual(send_token.wake_job(), 0, 'once per silence')
            beat(int(time.time()) - 45 * 60)   # heard again, then silent again
            self.assertEqual(send_token.wake_job(), 1)
            self.row()['status'] = 'Ended'
            beat(int(time.time()) - 60 * 60)
            self.assertEqual(send_token.wake_job(), 0, 'no live token: nothing to send while locked')
        self.assertEqual(woken, [(['pm@x'], 'send_wake', ())] * 2)
        message = push_rules.message('t' * 120, push_rules.SEND_WAKE)['message']
        self.assertEqual(set(message['data']), {'v', 'kind'}, 'no name, amount, place or count')
        self.assertEqual((message['android']['priority'], message['android']['ttl']), ('HIGH', '86400s'))
        with mock.patch.object(service, '_sender', return_value=None):
            self.assertEqual(send_token.wake_job(), 0, 'no phone alerts on this site')
        # Google took it for none of the phones: tried again in the same silence, marked once it goes.
        self.row()['status'] = 'Live'
        beat(int(time.time()) - 90 * 60)
        tries = []
        failing = types.SimpleNamespace(deliver=lambda users, kind, *more: tries.append(list(users)) and 0)
        with mock.patch.object(service, '_sender', return_value=failing):
            self.assertEqual((send_token.wake_job(), send_token.wake_job()), (0, 0))
        self.assertEqual(tries, [['pm@x'], ['pm@x']], 'a failed wake-up is not marked as sent')
        with mock.patch.object(service, '_sender', return_value=sender):
            self.assertEqual((send_token.wake_job(), send_token.wake_job()), (1, 0))
        from erpnext_drive_integrations.custom_hr import presence_hooks
        self.assertIn(send_token.__name__ + '.wake_job', presence_hooks.scheduler_events['cron']['*/15 * * * *'])
        # The silence is the admin setting `send_wake_after_minutes` (owner review, 11 December 2026).
        from erpnext_drive_integrations.custom_hr import app_settings
        beat(int(time.time()) - 100 * 60)
        with mock.patch.object(service, '_sender', return_value=sender), \
                mock.patch.object(app_settings, 'value', side_effect=lambda key: {'send_wake_after_minutes': 120}[key]):
            self.assertEqual(send_token.wake_job(), 0, 'silent 100 minutes, the setting says 120')

    def test_send_wake_after_minutes_is_a_checked_admin_setting(self):
        from erpnext_drive_integrations.custom_hr import app_settings
        setting = app_settings.BY_KEY['send_wake_after_minutes']
        self.assertEqual((setting.default, setting.low, setting.high, setting.phone), (30, 15, 240, False))
        self.assertEqual(app_settings.check(setting, 240), 240)
        for bad in (14, 241):
            with self.subTest(bad=bad), self.assertRaises(app_settings.SettingError):
                app_settings.check(setting, bad)

    def test_it_rests_after_days_without_opening_the_app_and_works_again_at_the_next_opening_P_next(self):
        # P311 (owner and MD, 20 December 2026): `send_key_idle_days` (default 3, owner only, 1 to 30). An opening is a request
        # of the key phone's normal app sign-in; the time is the one the sign-in already keeps (no new personal data).
        from erpnext_drive_integrations.custom_hr import presence_rules as rules

        def last_opened(days_ago):
            with sso.registry() as db:
                db.execute('UPDATE mobile_tokens SET last_seen=?', (int(time.time() - days_ago * mobile.DAY),))

        def binding():
            with sso.registry() as db:
                return db.execute('SELECT * FROM mobile_tokens WHERE hash=?', (mobile.digest('t-phone'),)).fetchone()
        last_opened(2.9)
        self.assertEqual(self.send(self.raw), 'pm@x')
        last_opened(3.1)
        self.refused_send('send_token_invalid', self.raw)
        self.assertEqual(self.row()['status'], 'Live', 'resting, not ended')
        self.assertNotIn('end_job', gates.JOBS)
        # Requests under the token itself never count as an opening.
        self.assertLess(binding()['last_seen'], time.time() - 3 * mobile.DAY)
        # The person opens the app with the fingerprint: a request of the phone's normal app sign-in.
        self.app_request()
        with mock.patch.object(presence, 'request_device', return_value=rules.PHONE), \
                mock.patch.object(presence, 'suspended', return_value=False), \
                mock.patch.object(presence, 'note_phone'):
            fake.local.request = types.SimpleNamespace(path='/api/method/' + P + 'custom_hr.api.bootstrap', method='GET')
            presence.check_request()
        self.assertGreater(binding()['last_seen'], time.time() - 60)
        self.assertEqual(self.send(self.raw), 'pm@x')
        # A background renewal of the sign-in keeps the time of the last opening.
        last_opened(3.1)
        self.assertLess(mobile.binding_last_seen(binding(), int(time.time())), time.time() - 3 * mobile.DAY)
        # The admin's setting decides.
        with mock.patch.object(app_settings, 'value', side_effect=lambda key: {'send_key_idle_days': 5}[key]):
            self.assertEqual(self.send(self.raw), 'pm@x')

    def test_two_tokens_of_one_sign_in_count_the_newest_opening_P311(self):
        # Owner's review of b5cff820: a stale Active token of the same sign-in never makes the person look idle.
        self.signed_in_app(token='t-old')  # the same browser sign-in
        fake.db.tokens = {'t-old': fake.db.tokens.pop('t-old'), **fake.db.tokens}  # found first
        with sso.registry() as db:
            db.execute('UPDATE mobile_tokens SET last_seen=? WHERE hash=?',
                       (int(time.time() - 5 * mobile.DAY), mobile.digest('t-old')))
            db.execute('UPDATE mobile_tokens SET last_seen=? WHERE hash=?',
                       (int(time.time() - 1 * mobile.DAY), mobile.digest('t-phone')))
        self.assertEqual(self.send(self.raw), 'pm@x')
        with sso.registry() as db:  # and both stale: it rests
            db.execute('UPDATE mobile_tokens SET last_seen=? WHERE hash=?',
                       (int(time.time() - 4 * mobile.DAY), mobile.digest('t-phone')))
        self.refused_send('send_token_invalid', self.raw)

    def test_only_the_key_phones_own_app_sign_in_counts_as_an_opening_P311(self):
        # Never a request under the send-only token, a browser (cookie) session on the phone, or a tablet.
        from erpnext_drive_integrations.custom_hr import presence_rules as rules
        old = int(time.time() - 4 * mobile.DAY)

        def seen():
            with sso.registry() as db:
                return db.execute('SELECT last_seen FROM mobile_tokens WHERE hash=?', (mobile.digest('t-phone'),)).fetchone()[0]

        def request(device, binding=True, send_only=False):
            with sso.registry() as db:
                db.execute('UPDATE mobile_tokens SET last_seen=?', (old,))
            self.app_request()
            if not binding:
                fake.local.cloud_native_binding = None  # a browser session: a cookie, no app token
            fake.local.request = types.SimpleNamespace(path='/api/method/' + P + 'custom_hr.api.bootstrap', method='GET')
            with mock.patch.object(presence, 'request_device', return_value=device), \
                    mock.patch.object(presence, 'suspended', return_value=False), \
                    mock.patch.object(presence, 'note_phone'), mock.patch.object(presence, 'second_device'), \
                    mock.patch.object(send_token, 'in_use', return_value=send_only):
                presence.check_request()
            return seen()

        self.assertGreater(request(rules.PHONE), old, 'the key phone app opened: counts')
        self.assertEqual(request(rules.PHONE, send_only=True), old, 'the send-only token: never')
        self.assertEqual(request(rules.PHONE, binding=False), old, 'a browser session on the phone: never')
        self.assertEqual(request('tablet'), old, 'a tablet: never')

    def test_send_key_idle_days_is_a_checked_owner_setting(self):
        setting = app_settings.BY_KEY['send_key_idle_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only, setting.phone),
                         (3, 1, 30, True, True))
        for bad in (0, 31):
            with self.subTest(bad=bad), self.assertRaises(app_settings.SettingError):
                app_settings.check(setting, bad)

    def test_another_persons_end_does_not_touch_it(self):
        self.assertEqual(send_token.end('hr@x', 'kill_switch'), 0)
        self.assertEqual(self.send(self.raw), 'pm@x')


if __name__ == '__main__':
    unittest.main()
