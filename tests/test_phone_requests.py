"""Approve on the phone, started on a computer (P183): the real `custom_hr.phone_requests` and `custom_hr.presence`
on the fake site of `test_presence_gates`, with the alert sender and a small table for the requests.

These checks fail if a verify, approve or pay passes on a computer or tablet; if pressing it there does not reach
the person's phone, or reaches it for a route that is not a person's own second device (an API key, a session
without a device, an Apple sign-in, a document that does not exist, a person without a phone); if the alert names
the document; if the same press floods the phone; if the list is given to anything but the key phone, or shows
another person's requests; if a decision on the phone, a cancel, the kill switch or the time limit leaves a
request waiting; or if the computer cannot tell what happened.
"""
import datetime
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402  (the fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.custom_hr import kill_switch, phone_requests, presence  # noqa: E402
from erpnext_drive_integrations.notifications import approvals  # noqa: E402
from erpnext_drive_integrations.notifications import service as notices  # noqa: E402

fake = gates.fake
REQUEST = phone_requests.REQUEST


class Sender:
    def __init__(self):
        self.sent = []

    def deliver(self, users, kind, about=None, marks=None, extra=None, seqs=None):
        self.sent.append(dict(users=users, kind=kind, about=about, marks=marks, extra=extra, seqs=seqs))
        return len(users)


class PhoneRequests(gates.Site):
    def setUp(self):
        super().setUp()
        self.rows, self.sender = {}, Sender()
        self.documents = {('Payment Entry', 'PAY-1'): '2026-12-02 10:00:00.000000',
                          ('Purchase Order', 'PO-1'): '2026-12-02 10:05:00.000000',
                          ('Purchase Order', 'PO-2'): '2026-12-02 10:06:00.000000'}
        self.phones = {'pm@x'}
        gates.SETTINGS['phone_request_keep_hours'] = 24
        fake.UniqueValidationError = getattr(fake, 'UniqueValidationError', type('UniqueValidationError', (Exception,), {}))
        gates.utils.get_datetime = lambda v: v if isinstance(v, datetime.datetime) else datetime.datetime.fromisoformat(str(v))
        self.base_get_value, self.base_exists = fake.db.get_value, fake.db.exists
        patches = [
            mock.patch.object(fake, 'get_all', side_effect=self.get_all),
            mock.patch.object(fake, 'get_doc', side_effect=self.get_doc),
            mock.patch.object(fake.db, 'get_value', side_effect=self.get_value),
            mock.patch.object(fake.db, 'set_value', side_effect=self.set_value),
            mock.patch.object(fake.db, 'exists', side_effect=self.exists),
            mock.patch.object(notices, '_sender', side_effect=lambda: self.sender),
            mock.patch.object(notices, '_mark', side_effect=lambda user, doctype, name: f'mark-{user}-{name}'),
            # Whether the app opens it: the documents here are business documents with a route and a step for this person.
            mock.patch.object(approvals, '_decided_here', side_effect=lambda doctype: doctype not in ('Data Import', REQUEST)),
            mock.patch.object(approvals, '_why_not', side_effect=lambda doctype, name, user: self.closed.get(name)),
            mock.patch.object(approvals, '_actions', side_effect=lambda doc, user: self.steps),
            mock.patch.object(kill_switch, 'record'),
            mock.patch.object(phone_requests, '_count', side_effect=self.count),
        ]
        self.window, self.cache_away = {}, False
        self.closed, self.steps = {}, ['Approve', 'Reject']
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    # ---------- the window: the cache's counter, which ends with the window ----------
    def count(self, user):
        if self.cache_away:
            raise ConnectionError('no cache')
        count, ends = self.window.get(user, (0, datetime.datetime.min))
        if ends <= gates.NOW[0]:
            count, ends = 0, gates.NOW[0] + datetime.timedelta(seconds=phone_requests.BUNDLE_SECONDS)
        self.window[user] = (count + 1, ends)
        return count + 1

    # ---------- the small table ----------
    def match(self, row, filters):
        for key, want in (filters or {}).items():
            have = row.get(key)
            if isinstance(want, (list, tuple)):
                if want[0] == '<' and not (have < want[1]):
                    return False
                if want[0] == '>=' and not (have >= want[1]):
                    return False
            elif have != want:
                return False
        return True

    def get_all(self, doctype, filters=None, fields=None, pluck=None, order_by=None, limit=None, **_):
        if doctype != REQUEST:
            return []
        found = [r for r in self.rows.values() if self.match(r, filters)]
        key, reverse = 'creation', False
        if order_by:
            key, reverse = order_by.split()[0], order_by.endswith('desc')
        found.sort(key=lambda r: r.get(key) or datetime.datetime.min, reverse=reverse)
        found = found[:limit] if limit else found
        return [r[pluck] for r in found] if pluck else [gates.Bag(r) for r in found]

    def get_doc(self, data, name=None):
        test = self
        if name:
            return gates.Bag(doctype=data, name=name)

        class Doc(gates.Bag):
            def insert(self, **_):
                if any(r.get('open_key') == self.get('open_key') for r in test.rows.values()):
                    raise fake.UniqueValidationError()
                self['name'] = f'PAR-{len(test.rows) + 1}'
                self['creation'] = gates.NOW[0]
                test.rows[self['name']] = dict(self)
                return self
        doc = Doc(data)
        doc.flags = gates.Bag()
        return doc

    def get_value(self, doctype, filters, field=None, as_dict=False, **_):
        if doctype == REQUEST:
            for row in self.rows.values():
                if self.match(row, filters):
                    return gates.Bag({f: row.get(f) for f in field}) if as_dict else row.get(field)
            return None
        if isinstance(filters, str) and (doctype, filters) in self.documents and field == 'modified':
            return self.documents[(doctype, filters)]
        return self.base_get_value(doctype, filters, field, as_dict=as_dict)

    def set_value(self, doctype, name, values, value=None, update_modified=True):
        if doctype == REQUEST:
            self.rows[name].update(values if isinstance(values, dict) else {values: value})

    def exists(self, doctype, filters=None):
        if doctype == 'Mobile Device':
            return filters['user'] in self.phones
        if doctype == REQUEST:
            return any(self.match(r, filters) for r in self.rows.values())
        if isinstance(filters, str) and (doctype, filters) in self.documents:
            return True
        return self.base_exists(doctype, filters) if doctype == 'Presence Incident' else False

    def waiting(self, user='pm@x'):
        return sorted(r['reference_name'] for r in self.rows.values() if r['user'] == user and r['state'] == 'Waiting')

    def press(self, claim='qr', doctype='Payment Entry', name='PAY-1', action='approve', sid=None):
        self.sign_in(claim, sid=sid or f'sid-{claim}')
        fake.local.response = {}
        with self.assertRaises(Exception):
            presence.guard(action, doctype, name)
        return fake.local.response.get('code')

    # ---------- the checks ----------
    def test_what_the_phone_cannot_open_is_not_said_to_be_sent_there(self):
        # The computer said "Sent to your phone" for a document without a route, and nothing could be opened there.
        self.closed = {'PAY-1': ('This document has no approval.', 'no_workflow', None)}
        self.assertEqual(self.press('qr'), 'phone_only')
        self.closed, self.steps = {}, []
        self.assertEqual(self.press('qr', sid='no-step'), 'phone_only', 'opened, but there is nothing to decide for this person')
        self.assertEqual((self.rows, self.sender.sent), ({}, []))

    def test_without_a_route_the_computer_says_so_and_does_not_point_at_the_phone(self):
        self.closed = {'PAY-1': ('This document has no approval.', 'no_workflow', None)}
        said = []
        with mock.patch.object(presence, 'refuse', side_effect=lambda text, code, *a: said.append((text, code)) or (_ for _ in ()).throw(ValueError)), \
                mock.patch.object(approvals, '_decided_here', lambda doctype: doctype != 'Team Task'):
            for doctype, route in (('Payment Entry', None), ('Payment Entry', 'a route'), ('Attendance Request', None), ('Team Task', None), (None, None)):
                self.sign_in('qr', sid=f's-{doctype}-{route}')
                with mock.patch.object(approvals, 'workflow_of', lambda doctype: route), self.assertRaises(ValueError):  # noqa: B023
                    presence.guard('approve', doctype, 'PAY-1' if doctype == 'Payment Entry' else None)
        honest = ('This needs approval steps, and there are none yet. Ask an administrator.', 'phone_only')
        phone = ('Approve this on your phone. It cannot be done on this device.', 'phone_only')
        self.assertEqual(said, [honest, phone, phone, phone, phone])

    def test_pages_of_our_own_are_still_sent_to_the_phone(self):
        self.documents[('Attendance Request', 'AR-1')] = self.documents[('Payment Entry', 'PAY-1')]
        self.closed = {'AR-1': ('This document has no approval.', 'no_workflow', None)}
        self.assertEqual(self.press('qr', 'Attendance Request', 'AR-1'), 'sent_to_phone')

    def test_a_document_that_moved_on_closes_every_waiting_request_for_it(self):
        # The app's approval_decide names no document to the guard, so the computer stayed on "Waiting".
        self.press('qr')
        self.press('qr', 'Purchase Order', 'PO-1')
        self.assertEqual(phone_requests.closed('Payment Entry', 'PAY-1'), 1)
        self.assertEqual(phone_requests.status('Payment Entry', 'PAY-1')['state'], 'done')
        self.assertEqual(self.waiting(), ['PO-1'])

    def test_the_refusal_names_the_document_for_the_desk_panel(self):
        self.assertEqual(self.press('qr'), 'sent_to_phone')
        self.assertEqual(fake.local.response.get('phone_request'), {'doctype': 'Payment Entry', 'name': 'PAY-1'})

    def test_a_refusal_that_sends_nothing_names_no_document(self):
        self.assertEqual(self.press('qr', doctype='Journal Entry', name='new-journal-entry-1'), 'phone_only')
        self.assertNotIn('phone_request', fake.local.response)

    def test_an_approve_on_a_computer_is_not_done_there_and_goes_to_the_phone(self):
        self.assertEqual(self.press('qr'), 'sent_to_phone')
        self.assertIn('open_job', gates.JOBS)
        self.assertEqual(self.waiting(), ['PAY-1'])
        row = next(iter(self.rows.values()))
        self.assertEqual((row['action'], row['source_device'], row['pushes'], len(row['source_session'])),
                         ('approve', 'qr', 1, 12))
        self.assertEqual(len(self.sender.sent), 1)

    def test_the_alert_never_names_the_document(self):
        self.press('tablet', action='pay')
        sent = self.sender.sent[0]
        self.assertEqual((sent['users'], sent['kind'], sent['about']), (['pm@x'], 'approve_on_phone', 'payment'))
        self.assertEqual(sent['marks'], {'pm@x': 'mark-pm@x-PAY-1'})
        self.assertEqual(sent['extra'], {'needs': 'decide', 'sound': sent['extra']['sound']})
        self.assertIsInstance(sent['seqs']['pm@x'], int)
        self.assertNotIn('PAY-1', str({k: v for k, v in sent.items() if k != 'marks'}))
        self.assertNotIn('Payment Entry', str(sent))

    def test_every_other_route_is_refused_and_sends_nothing(self):
        for claim in ('apple', None):
            self.assertEqual(self.press(claim, sid=f's-{claim}'), 'phone_only')
        self.sign_in('qr', sid='with-key')
        fake.local.headers = {'Authorization': 'token key:secret'}
        self.forget_device()
        self.refused('phone_only', presence.guard, 'approve', 'Payment Entry', 'PAY-1')
        fake.local.headers = {}
        for doctype, name in ((None, None), ('Payment Entry', None), ('Payment Entry', 'new-payment-entry-1'),
                              ('Payment Entry', 'PAY-404'), ('Data Import', 'IMP-1'), (REQUEST, 'PAR-1')):
            self.assertEqual(self.press('qr', doctype, name, sid=f's-{name}'), 'phone_only', (doctype, name))
        self.phones.clear()
        self.assertEqual(self.press('qr', sid='no-phone'), 'phone_only', 'nobody to send it to')
        self.assertEqual(self.rows, {})
        self.assertEqual(self.sender.sent, [])

    def test_an_amend_on_a_computer_makes_no_phone_request_and_tells_nothing(self):
        # P238: the amend's guard names no document, so whether one exists cannot be learnt from a computer.
        from erpnext_drive_integrations.notifications import approvals
        for name in ('PO-1', 'PO-404'):
            self.sign_in('qr', sid=f'sid-{name}')
            fake.local.response = {}
            with self.assertRaises(Exception):
                approvals.amend('Purchase Order', name, '2026-12-02 10:05:00.000000', 'Wrong supplier')
            self.assertEqual(fake.local.response.get('code'), 'phone_only', name)
        self.assertEqual((self.rows, self.sender.sent), ({}, []))

    def test_a_submit_on_a_computer_is_untouched(self):
        self.sign_in('qr')
        presence.guard('submit', 'Purchase Order', 'PO-1')
        self.assertEqual(self.rows, {})

    def test_the_same_press_does_not_flood_the_phone(self):
        self.press('qr')
        self.press('qr')
        self.assertEqual((len(self.rows), len(self.sender.sent)), (1, 1))
        gates.NOW[0] += datetime.timedelta(seconds=31)
        self.press('qr')
        self.assertEqual((len(self.rows), len(self.sender.sent)), (1, 2), 'one request, sent again')
        self.assertEqual(next(iter(self.rows.values()))['pushes'], 2)

    def test_the_list_is_for_the_key_phone_and_only_the_persons_own(self):
        self.press('qr')
        gates.NOW[0] += datetime.timedelta(minutes=1)
        self.press('qr', 'Purchase Order', 'PO-1')
        self.phones.add('hr@x')
        self.sign_in('qr', user='hr@x', sid='hr-laptop')
        with self.assertRaises(Exception):
            presence.guard('approve', 'Payment Entry', 'PAY-1')
        for claim in ('qr', 'tablet', 'apple', None):
            self.sign_in(claim, sid=f'list-{claim}')
            self.refused('phone_only', phone_requests.pending)
        self.sign_in('phone', sid='phone')
        answer = phone_requests.pending()
        self.assertEqual([(i['doctype'], i['name'], i['action'], i['mark'], i['version'], i['from'])
                          for i in answer['items']],
                         [('Payment Entry', 'PAY-1', 'approve', 'mark-pm@x-PAY-1', '2026-12-02 10:00:00.000000', 'qr'),
                          ('Purchase Order', 'PO-1', 'approve', 'mark-pm@x-PO-1', '2026-12-02 10:05:00.000000', 'qr')])
        self.assertEqual(answer['count'], 2)
        self.assertEqual(answer['items'][0]['about'], 'payment')
        self.assertTrue(answer['items'][0]['pushed_at'])

    def test_a_changed_item_shows_its_new_version_beside_the_one_that_was_pressed(self):
        self.press('qr')
        self.documents[('Payment Entry', 'PAY-1')] = '2026-12-02 11:30:00.000000'
        self.sign_in('phone', sid='phone')
        item = phone_requests.pending()['items'][0]
        self.assertEqual((item['pressed_version'], item['version']),
                         ('2026-12-02 10:00:00.000000', '2026-12-02 11:30:00.000000'),
                         'the phone can tell it changed before its first look')

    def test_pressing_again_after_a_change_takes_the_new_version_as_pressed(self):
        self.press('qr')
        self.documents[('Payment Entry', 'PAY-1')] = '2026-12-02 11:30:00.000000'
        gates.NOW[0] += datetime.timedelta(seconds=31)
        self.sign_in('qr', sid='again')
        self.press('qr')
        self.sign_in('phone', sid='phone')
        item = phone_requests.pending()['items'][0]
        self.assertEqual(item['pressed_version'], item['version'])

    def test_a_deleted_document_leaves_the_list(self):
        self.press('qr')
        del self.documents[('Payment Entry', 'PAY-1')]
        self.sign_in('phone', sid='phone')
        self.assertEqual(phone_requests.pending(), {'items': [], 'count': 0})
        self.assertEqual(self.waiting(), [])

    def test_deciding_on_the_phone_closes_it_and_the_computer_sees_it(self):
        self.press('qr')
        self.assertEqual(phone_requests.status('Payment Entry', 'PAY-1')['state'], 'waiting')
        self.sign_in('phone', sid='phone')
        presence.guard('approve', 'Payment Entry', 'PAY-1')
        self.assertEqual(self.waiting(), [])
        self.sign_in('qr', sid='sid-qr-2')
        answer = phone_requests.status('Payment Entry', 'PAY-1')
        self.assertEqual((answer['state'], answer['pushes']), ('done', 1))
        self.assertEqual(phone_requests.status('Purchase Order', 'PO-1'), {'state': 'none'})

    def test_send_again_and_cancel_on_the_computer(self):
        self.press('qr')
        self.assertEqual(code_of(self, phone_requests.resend, 'Payment Entry', 'PAY-1'), 'too_soon')
        self.assertGreater(phone_requests.status('Payment Entry', 'PAY-1')['resend_after_s'], 0)
        gates.NOW[0] += datetime.timedelta(seconds=31)
        fake.enqueue = lambda method, queue=None, enqueue_after_commit=True, **kw: phone_requests.push(**kw)
        self.addCleanup(setattr, fake, 'enqueue', gates.enqueue)
        self.assertEqual(phone_requests.resend('Payment Entry', 'PAY-1')['pushes'], 2)
        self.assertEqual(len(self.sender.sent), 2)
        self.assertEqual(phone_requests.cancel('Payment Entry', 'PAY-1')['state'], 'cancelled')
        self.assertEqual(self.waiting(), [])
        self.assertEqual(code_of(self, phone_requests.cancel, 'Payment Entry', 'PAY-1'), 'no_request')
        self.assertEqual(code_of(self, phone_requests.resend, 'Purchase Order', 'PO-1'), 'no_request')
        # After a cancel the same press starts a new request.
        fake.enqueue = gates.enqueue
        self.assertEqual(self.press('qr', sid='again'), 'sent_to_phone')
        self.assertEqual(self.waiting(), ['PAY-1'])

    def test_the_kill_switch_cancels_what_the_other_devices_started(self):
        self.press('tablet')
        self.sign_in('phone', sid='phone')
        with mock.patch('erpnext_drive_integrations.custom_hr.signin_service.end_other_sessions'):
            answer = kill_switch.end()
        self.assertEqual(answer['cancelled_requests'], 1)
        self.assertEqual(self.waiting(), [])
        self.assertEqual(next(iter(self.rows.values()))['closed_because'], 'kill-switch')

    def test_a_request_that_waited_too_long_expires_and_the_limit_is_a_setting(self):
        self.press('qr')
        gates.NOW[0] += datetime.timedelta(hours=23)
        self.assertEqual(phone_requests.expire(), 0)
        gates.NOW[0] += datetime.timedelta(hours=2)
        self.assertEqual(phone_requests.expire(), 1)
        self.assertEqual(next(iter(self.rows.values()))['state'], 'Expired')
        from erpnext_drive_integrations.custom_hr import app_settings
        spec = app_settings.BY_KEY['phone_request_keep_hours']
        self.assertEqual((spec.default, spec.low, spec.high, spec.phone), (24, 1, 72, False))

    def test_the_request_is_queued_whatever_the_refusal_rolls_back(self):
        text = (Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations' / 'custom_hr' /
                'phone_requests.py').read_text(encoding='utf-8')
        offer = text.split('def offer(')[1].split('\ndef ')[0]
        self.assertIn('enqueue_after_commit=False', offer)
        self.assertNotIn('db.commit(', text)

    # ---------- several documents approved together ----------
    def press_together(self, *more):
        code = self.press('qr')
        for doctype, name in more:
            self.press('qr', doctype, name)
        return code

    def test_several_documents_approved_together_send_two_alerts_not_one_each(self):
        self.documents.update({('Purchase Order', f'PO-{n}'): '2026-12-02 10:06:00.000000' for n in range(3, 9)})
        more = [('Purchase Order', f'PO-{n}') for n in range(1, 9)]
        self.assertEqual(self.press_together(*more), 'sent_to_phone')
        self.assertEqual([s['about'] for s in self.sender.sent], ['payment', 'approvals'])
        self.assertEqual(len(self.waiting()), 9, 'each document keeps its own request')
        self.assertEqual(len({r['open_key'] for r in self.rows.values()}), 9)

    def test_each_document_is_still_its_own_item_in_the_list(self):
        self.press_together(('Purchase Order', 'PO-1'), ('Purchase Order', 'PO-2'))
        self.sign_in('phone', sid='phone')
        answer = phone_requests.pending()
        self.assertEqual(answer['count'], 3)
        self.assertEqual([(i['doctype'], i['name'], i['mark']) for i in answer['items']],
                         [('Payment Entry', 'PAY-1', 'mark-pm@x-PAY-1'), ('Purchase Order', 'PO-1', 'mark-pm@x-PO-1'),
                          ('Purchase Order', 'PO-2', 'mark-pm@x-PO-2')])

    def test_the_alert_for_several_names_no_document(self):
        self.press_together(('Purchase Order', 'PO-1'), ('Purchase Order', 'PO-2'))
        sent = self.sender.sent[1]
        self.assertEqual((sent['users'], sent['kind'], sent['about']), (['pm@x'], 'approve_on_phone', 'approvals'))
        self.assertEqual(set(sent['extra']), {'needs', 'sound'})
        self.assertEqual(sent['extra']['needs'], 'decide')
        mark = sent['marks']['pm@x']
        self.assertEqual(mark, 'mark-pm@x-several')
        self.assertIsInstance(sent['seqs']['pm@x'], int)
        for leak in ('PAY-1', 'PO-1', 'PO-2', 'Payment Entry', 'Purchase Order', 'payment', 'purchase'):
            self.assertNotIn(leak, str(sent))
        # What reaches the phone is only the six fields, with the real message builder.
        from erpnext_drive_integrations.mobile_push import rules as push_rules
        data = push_rules.message('t' * 120, sent['kind'], sent['about'], mark, sent['extra'], sent['seqs']['pm@x'])
        self.assertEqual(set(data['message']['data']), {'v', 'kind', 'about', 'mark', 'seq', 'needs', 'sound'})

    def test_a_single_document_is_alerted_as_before_and_at_once(self):
        self.press('qr')
        self.assertEqual(len(self.sender.sent), 1)
        sent = self.sender.sent[0]
        self.assertEqual((sent['about'], sent['marks'], sent['extra']['needs']),
                         ('payment', {'pm@x': 'mark-pm@x-PAY-1'}, 'decide'))
        text = (Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations' / 'custom_hr' / 'phone_requests.py').read_text(encoding='utf-8')
        self.assertNotIn('time.sleep', text, 'no job waits')

    def test_presses_after_the_window_are_alerted_again(self):
        self.press_together(('Purchase Order', 'PO-1'))
        gates.NOW[0] += datetime.timedelta(seconds=phone_requests.BUNDLE_SECONDS)
        self.press('qr', 'Purchase Order', 'PO-2')
        self.assertEqual([s['about'] for s in self.sender.sent], ['payment', 'approvals', 'purchase'])

    def test_another_persons_requests_are_not_counted_with_mine(self):
        self.assertEqual(self.count('pm@x'), 1)
        self.assertEqual(self.count('other@x'), 1)
        self.assertEqual(self.count('pm@x'), 2)

    def test_the_alert_leaves_only_after_the_request_is_saved(self):
        waiting = []
        hook = types.SimpleNamespace(add=waiting.append)
        with mock.patch.object(fake.db, 'after_commit', hook, create=True):
            self.press_together(('Purchase Order', 'PO-1'))
            self.assertEqual(self.sender.sent, [], 'nothing leaves before the commit')
            self.assertEqual(len(self.waiting()), 2, 'the rows are there first')
            for send in waiting:
                send()
        self.assertEqual([s['about'] for s in self.sender.sent], ['payment', 'approvals'])
        rolled_back = []
        with mock.patch.object(fake.db, 'after_commit', types.SimpleNamespace(add=rolled_back.append), create=True):
            gates.NOW[0] += datetime.timedelta(minutes=5)
            self.press('qr', 'Purchase Order', 'PO-9')
        self.assertEqual(len(self.sender.sent), 2, 'a job that never commits sends nothing')

    def test_without_the_cache_each_document_is_alerted(self):
        self.cache_away = True
        self.press_together(('Purchase Order', 'PO-1'), ('Purchase Order', 'PO-2'))
        self.assertEqual([s['about'] for s in self.sender.sent], ['payment', 'purchase', 'purchase'])

    def test_the_same_press_and_a_resend_stay_per_document(self):
        self.press_together(('Purchase Order', 'PO-1'))
        self.press('qr')  # the same press again within 30 seconds
        self.assertEqual(len(self.sender.sent), 2)
        gates.NOW[0] += datetime.timedelta(seconds=31)
        fake.enqueue = lambda method, queue=None, enqueue_after_commit=True, **kw: phone_requests.push(**kw)
        self.addCleanup(setattr, fake, 'enqueue', gates.enqueue)
        phone_requests.resend('Purchase Order', 'PO-1')
        self.assertEqual([s['about'] for s in self.sender.sent], ['payment', 'approvals', 'purchase'])
        self.assertEqual(self.sender.sent[2]['marks'], {'pm@x': 'mark-pm@x-PO-1'})

    def test_the_counter_ends_with_its_window_and_cannot_be_left_without_an_end(self):
        import ast
        text = (Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations' / 'custom_hr' / 'phone_requests.py').read_text(encoding='utf-8')
        body = [ast.get_source_segment(text, n) for n in ast.parse(text).body
                if isinstance(n, ast.FunctionDef) and n.name == '_count'][0]
        self.assertIn('count == 1 or frappe.cache.ttl(key) < 0', body)
        self.assertIn('frappe.cache.expire(key, BUNDLE_SECONDS)', body)
        self.assertTrue(5 <= phone_requests.BUNDLE_SECONDS <= 30)


def code_of(test, call, *args):
    fake.local.response = {}
    with test.assertRaises(Exception):
        call(*args)
    return fake.local.response.get('code')


if __name__ == '__main__':
    unittest.main()
