"""mobile-push behaviour on a fake site (P123, the review of #82): the calls and the sender as they run, not their text.

Google is faked: no network is used. These fail if a failure at Google stops the caller, if a bare 404 switches a
phone off, if a removed phone's address is kept in Deleted Document, or if one person can remove another's phone.
"""
import datetime
import json
import sys
import types
import unittest
from unittest import mock

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='asha@example.com')
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.ValidationError = type('ValidationError', (Exception,), {})


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **_: (lambda f: f)
utils = types.ModuleType('frappe.utils')
NOW = [datetime.datetime(2026, 11, 29, 12, 0)]
utils.now_datetime = lambda: NOW[0]
fake.rate_limiter, fake.utils = limiter, utils
sys.modules.update({'frappe': fake, 'frappe.rate_limiter': limiter, 'frappe.utils': utils})
SEND = 'Mobile Push Send'


def matches(row, filters):
    for key, want in (filters or {}).items():
        have = row.get(key)
        if isinstance(want, list) and want:
            op, value = want
            if not {'in': lambda: have in value, 'is': lambda: (have is not None) == (value == 'set'),
                    '<=': lambda: have is not None and have <= value,
                    '<': lambda: have is not None and have < value,
                    '>=': lambda: have is not None and have >= value}[op]():
                return False
        elif have != want:
            return False
    return True


class Row(dict):
    __getattr__ = dict.get


class Site:
    """Mobile Device rows (`rows`), kept sends (`sends`, P299), deletes, the error log, the cache, the worker log and
    the queued jobs."""

    def __init__(self):
        self.rows, self.sends, self.deleted, self.logged, self.cache, self.lines, self.jobs = {}, {}, [], [], {}, [], []
        self.locked = []

    def table(self, doctype):
        return self.sends if doctype == SEND else self.rows

    def get_all(self, doctype, filters=None, fields=None, pluck=None, limit=None):
        found = [(name, row) for name, row in self.table(doctype).items() if matches(dict(row, name=name), filters)]
        return [name if pluck else types.SimpleNamespace(name=name, **row) for name, row in found][:limit]

    def delete_doc(self, doctype, name, ignore_permissions=False, force=False, delete_permanently=False):
        self.deleted.append((name, delete_permanently))
        self.rows.pop(name, None)

    def get_doc(self, values):
        site = self

        class Doc:
            def insert(self, ignore_permissions=False):
                name = 'MD-%d' % (len(site.rows) + len(site.deleted) + 1)
                site.rows[name] = {k: v for k, v in values.items() if k != 'doctype'}
                return self
        return Doc()

    def new_doc(self, doctype):
        site, values = self, {}

        class Doc:
            def update(self, more):
                values.update(more)

            def insert(self, ignore_permissions=False):
                self.name = 'PS-%d' % (len(site.sends) + 1)
                site.sends[self.name] = dict(values, modified=NOW[0])
                return self
        assert doctype == SEND
        return Doc()

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        changes = field if isinstance(field, dict) else {field: value}
        self.table(doctype)[name].update(changes, **({'modified': NOW[0]} if doctype == SEND and update_modified else {}))

    def get_value(self, doctype, name, fields, as_dict=False, for_update=False):
        if for_update:
            self.locked.append(name)
        if isinstance(name, dict):
            found = self.get_all(doctype, name, pluck=True)
            name = found[0] if found else None
        row = self.table(doctype).get(name)
        if row is None:
            return None
        if isinstance(fields, str):
            return row.get(fields)
        return Row({f: row.get(f) for f in fields}, name=name)

    def exists(self, doctype, filters):
        return bool(self.get_all(doctype, filters))

    def count(self, doctype, filters):
        return len(self.get_all(doctype, filters))

    def delete(self, doctype, filters):
        for name in self.get_all(doctype, filters, pluck=True):
            self.table(doctype).pop(name)

    def log_error(self, title, message):
        self.logged.append((title, message))

    def enqueue(self, method, **job):
        self.jobs.append((method, job))


site = Site()
fake.get_all, fake.delete_doc, fake.get_doc, fake.log_error = site.get_all, site.delete_doc, site.get_doc, site.log_error
fake.new_doc = site.new_doc
fake.db = types.SimpleNamespace(set_value=site.set_value, get_value=site.get_value, exists=site.exists,
                                count=site.count, delete=site.delete)
fake.cache = types.SimpleNamespace(get_value=lambda k: site.cache.get(k),
                                   set_value=lambda k, v, expires_in_sec=None: site.cache.__setitem__(k, v))
fake.enqueue = site.enqueue
fake.logger = lambda name=None: types.SimpleNamespace(info=site.lines.append)

from erpnext_drive_integrations.mobile_push import api, events, rules, sender  # noqa: E402

TOKEN = 'f' * 30 + ':APA91b' + 'x' * 120
OTHER = 'g' * 30 + ':APA91b' + 'y' * 120
KEY = {'project_id': 'demo', 'client_email': 'push@example.iam.gserviceaccount.com', 'private_key': 'not used'}


class Answer:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.ok = status, body, 200 <= status < 300
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError('no body')
        return self._body


def reset(user='asha@example.com'):
    site.__init__()
    NOW[0] = datetime.datetime(2026, 11, 29, 12, 0)
    fake.session.user = user
    fake.conf = {'mobile_push_fcm_key_file': '/run/secrets/fcm.json'}


class Calls(unittest.TestCase):
    def setUp(self):
        reset()

    def test_registering_replaces_my_older_phone_and_keeps_no_copy(self):
        api.register_device(TOKEN)
        api.register_device(OTHER)
        self.assertEqual([r['token'] for r in site.rows.values()], [OTHER])
        self.assertEqual(site.deleted, [('MD-1', True)], 'deleted for good: no copy in Deleted Document')

    def test_signing_out_removes_only_my_own_phone(self):
        api.register_device(TOKEN)
        fake.session.user = 'ravi@example.com'
        api.unregister_device(TOKEN)
        self.assertEqual(len(site.rows), 1, "another person's sign-out does not remove Asha's phone")
        fake.session.user = 'asha@example.com'
        api.unregister_device(TOKEN)
        self.assertEqual((site.rows, site.deleted[-1]), ({}, ('MD-1', True)))

    def test_guest_registers_nothing_and_a_bad_address_is_refused(self):
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.register_device(TOKEN)
        fake.session.user = 'asha@example.com'
        with self.assertRaises(fake.ValidationError):
            api.register_device('short')
        self.assertEqual(site.rows, {})

    def test_a_disabled_persons_phones_go_for_good(self):
        api.register_device(TOKEN)
        events.on_user_update(types.SimpleNamespace(name='asha@example.com', enabled=0))
        self.assertEqual((site.rows, site.deleted), ({}, [('MD-1', True)]))


class Sending(unittest.TestCase):
    def setUp(self):
        reset()
        api.register_device(TOKEN)
        site.cache[sender.CACHE_KEY] = ['access', 10 ** 12]

    def deliver(self, answer=None, error=None):
        post = mock.Mock(side_effect=error) if error else mock.Mock(return_value=answer)
        with mock.patch.object(sender, '_key', return_value=KEY), mock.patch.object(sender.requests, 'post', post):
            return sender.deliver(['asha@example.com'], 'approval', 'payment', {'asha@example.com': 'm' * 32})

    def test_an_accepted_message_counts(self):
        self.assertEqual(self.deliver(Answer(200, {})), 1)

    def test_each_phone_gets_its_persons_sequence(self):
        # S5 on #225: the person's `seq` goes into their message beside their mark; a job queued before it had none.
        post = mock.Mock(return_value=Answer(200, {}))
        with mock.patch.object(sender, '_key', return_value=KEY), mock.patch.object(sender.requests, 'post', post):
            sender.deliver(['asha@example.com'], 'remove', marks={'asha@example.com': 'm' * 32},
                           seqs={'asha@example.com': 42})
            sender.deliver(['asha@example.com'], 'remove', marks={'asha@example.com': 'm' * 32})
        sent = [call.kwargs['json']['message']['data'] for call in post.call_args_list]
        self.assertEqual([d.get('seq') for d in sent], ['42', None])

    def test_googles_trouble_never_stops_the_caller(self):
        self.assertEqual(self.deliver(error=sender.requests.ConnectionError('down')), 0)
        self.assertEqual(site.logged, [], 'P299: network trouble is tried again, not logged as lost')
        self.assertEqual([r['state'] for r in site.sends.values()], ['retry'])
        self.assertNotIn(TOKEN, str(site.logged) + str(site.sends) + str(site.lines), 'the address is never kept')

    def test_no_key_file_or_no_google_sign_in_sends_nothing_and_raises_nothing(self):
        with mock.patch.object(sender, '_key', side_effect=FileNotFoundError('gone')):
            self.assertEqual(sender.deliver(['asha@example.com'], 'approval'), 0)
        site.cache.clear()
        with mock.patch.object(sender, '_key', return_value=KEY), \
                mock.patch.object(sender.jwt, 'encode', return_value='signed'), \
                mock.patch.object(sender.requests, 'post', return_value=mock.Mock(
                    raise_for_status=mock.Mock(side_effect=sender.requests.HTTPError('401')))):
            self.assertEqual(sender.deliver(['asha@example.com'], 'approval'), 0)
        self.assertEqual([t for t, _ in site.logged], ['Mobile push not sent', 'Mobile push not sent'])

    def test_a_bare_404_keeps_the_phone_and_unregistered_deletes_it(self):
        self.assertEqual(self.deliver(Answer(404)), 0)
        self.assertEqual(site.rows['MD-1']['enabled'], 1, 'a wrong project answers 404 for every phone')
        self.deliver(Answer(404, {'error': {'code': 404, 'status': 'NOT_FOUND', 'message': 'Requested entity was not found.'}}))
        self.assertEqual((site.rows['MD-1']['enabled'], site.deleted), (1, []),
                         'NOT_FOUND without the UNREGISTERED code keeps the phone too')
        # What Google sends for an address that is gone (FCM HTTP v1): NOT_FOUND with errorCode UNREGISTERED.
        self.deliver(Answer(404, {'error': {'code': 404, 'status': 'NOT_FOUND', 'details': [
            {'@type': 'type.googleapis.com/google.firebase.fcm.v1.FcmError', 'errorCode': 'UNREGISTERED'}]}}))
        self.assertNotIn('MD-1', site.rows, 'P158: the dead address is deleted, not only switched off')
        self.assertEqual(site.deleted, [('MD-1', True)], 'deleted for good: no copy in Deleted Document')

    def test_a_bad_message_switches_nothing_off(self):
        self.deliver(Answer(400, {'error': {'status': 'INVALID_ARGUMENT'}}))
        self.assertEqual(site.rows['MD-1']['enabled'], 1)

    def test_the_rules_agree(self):
        self.assertFalse(rules.dead_token(404, None))


def later(**delta):
    NOW[0] = NOW[0] + datetime.timedelta(**delta)


class Retrying(unittest.TestCase):
    """P299 (S1, S4, S6 on #225): a send Google did not take is kept in the database and tried again the way Firebase
    documents it; a minute sweep queues the tries; a watchdog reports what is stuck."""

    def setUp(self):
        reset()
        api.register_device(TOKEN)
        site.cache[sender.CACHE_KEY] = ['access', 10 ** 12]
        self.posts = []

    def answer(self, *answers):
        """Google answers these, one per try (an exception for network trouble)."""
        queue = list(answers)

        def post(url, json=None, headers=None, timeout=None):
            self.posts.append(json)
            got = queue.pop(0)
            if isinstance(got, Exception):
                raise got
            return got
        return mock.patch.object(sender.requests, 'post', post)

    def deliver(self, *answers, kind='approval', record=None):
        with mock.patch.object(sender, '_key', return_value=KEY), self.answer(*answers):
            return sender.deliver(['asha@example.com'], kind, 'payment', {'asha@example.com': 'm' * 32},
                                  record=record)

    def kept(self):
        return list(site.sends.values())

    def run_due(self, *answers):
        """The minute sweep, then the queued jobs as the push worker runs them."""
        site.jobs.clear()
        sender.sweep()
        with mock.patch.object(sender, '_key', return_value=KEY), self.answer(*answers):
            for method, job in list(site.jobs):
                self.assertEqual(method, sender.JOB + 'resend')
                sender.resend(job['name'])

    def test_only_429_500_503_and_network_trouble_are_tried_again(self):
        for answer, kept in ((Answer(429), 1), (Answer(500), 1), (Answer(503), 1),
                             (sender.requests.ConnectionError('down'), 1), (sender.requests.Timeout('slow'), 1),
                             (Answer(400), 0), (Answer(401), 0), (Answer(403), 0), (Answer(404), 0)):
            site.sends.clear()
            self.assertEqual(self.deliver(answer), 0)
            self.assertEqual(len(self.kept()), kept, answer)
        self.assertEqual(self.deliver(Answer(200, {})), 1)
        self.assertEqual(self.kept(), [], 'nothing kept for a message Google took')

    def test_unregistered_still_removes_the_phone_and_ends_the_tries(self):
        self.deliver(Answer(503))
        later(minutes=1)
        self.run_due(Answer(404, {'error': {'details': [{'errorCode': 'UNREGISTERED'}]}}))
        self.assertNotIn('MD-1', site.rows)
        self.assertEqual([r['state'] for r in self.kept()], ['failed'])

    def test_the_first_wait_is_at_least_ten_seconds_and_the_waits_grow(self):
        self.deliver(Answer(503))
        waits = []
        for _ in range(4):
            row = self.kept()[0]
            waits.append((row['next_try'] - NOW[0]).total_seconds())
            NOW[0] = row['next_try']
            self.run_due(Answer(503))
        self.assertGreaterEqual(waits[0], 10)
        self.assertTrue(all(a < b for a, b in zip(waits, waits[1:])), waits)
        self.assertEqual(self.kept()[0]['attempts'], 5)

    def test_a_429_waits_at_least_a_minute_and_retry_after_is_honoured(self):
        self.deliver(Answer(429))
        self.assertGreaterEqual((self.kept()[0]['next_try'] - NOW[0]).total_seconds(), 60)
        site.sends.clear()
        self.deliver(Answer(503, headers={'Retry-After': '300'}))
        self.assertGreaterEqual((self.kept()[0]['next_try'] - NOW[0]).total_seconds(), 300)
        self.assertEqual(rules.retry_after('Wed, 21 Oct 2026 07:28:00 GMT', datetime.datetime(2026, 10, 21, 7, 27)), 60)
        self.assertIsNone(rules.retry_after('soon', NOW[0]))

    def test_given_up_after_sixty_minutes_and_logged_without_content(self):
        self.deliver(Answer(503))
        first = NOW[0]
        tries = 1
        while self.kept()[0]['state'] == 'retry':
            NOW[0] = self.kept()[0]['next_try']
            self.run_due(Answer(503))
            tries += 1
        self.assertLessEqual(NOW[0] - first, datetime.timedelta(minutes=60))
        self.assertGreaterEqual(NOW[0] - first, datetime.timedelta(minutes=55), 'tried until the hour is over')
        self.assertEqual((self.kept()[0]['attempts'], site.logged[-1][0]), (tries, 'Mobile push given up'))
        self.assertNotIn(TOKEN, str(site.logged) + str(site.sends))
        self.assertEqual(site.lines[-1], f'push approval failed attempt {tries}')
        self.assertEqual(rules.next_try(1, None, None, first, first + datetime.timedelta(minutes=61), 0), None)

    def test_the_next_try_is_in_the_database_so_a_restart_loses_nothing(self):
        self.deliver(sender.requests.ConnectionError('down'))
        site.jobs.clear()                       # the queue lost everything (worker or Redis restart)
        later(minutes=2)
        self.run_due(Answer(200, {}))           # the sweep reads the database and queues the try again
        self.assertEqual(self.kept(), [], 'taken by Google, so no longer kept')
        self.assertEqual(site.lines, ['push approval retry attempt 1', 'push approval sent attempt 2'])

    def test_the_sweep_queues_each_due_send_once_by_its_job_id(self):
        self.deliver(Answer(503))
        sender.sweep()
        self.assertEqual(site.jobs, [], 'not before its time')
        later(minutes=1)
        sender.sweep()
        sender.sweep()
        name = next(iter(site.sends))
        self.assertEqual({(m, j['job_id'], j['deduplicate'], j['queue']) for m, j in site.jobs},
                         {(sender.JOB + 'resend', f'mobile_push_send:{name}', True, 'short')},
                         'the same job id: Frappe skips the second while the first is queued')
        fake.conf['workers'] = {'push': {'timeout': 120}}
        with mock.patch.object(sender, '_push_worker', return_value=True):
            self.assertEqual(sender.queue(), 'push', 'its own queue once the site has a worker for it')

    def test_the_alert_id_is_the_same_in_every_try(self):
        with mock.patch.object(sender, '_service', return_value=mock.Mock(still_waits=lambda name: True)):
            self.deliver(Answer(503), kind='approval', record='REC-1')
            later(minutes=1)
            self.run_due(Answer(200, {}))
        ids = [m['message']['data']['alert_id'] for m in self.posts]
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ids[0], rules.alert_id('REC-1'), 'fixed by the record: a second job for it gives the same id')
        self.assertFalse(any('event_id' in m['message']['data'] for m in self.posts),
                         'never `event_id`: the app reads a push carrying it as a chat message')
        self.assertNotIn('REC-1', json.dumps(self.posts))
        self.deliver(Answer(200, {}))
        self.assertNotEqual(self.posts[-1]['message']['data']['alert_id'], ids[0], 'another alert, another id')

    def test_approval_and_returned_alerts_live_a_day_others_an_hour(self):
        for kind, ttl in (('approval', '86400s'), ('returned', '86400s'), ('verify', '86400s'),
                          ('approve_on_phone', '86400s'), ('send_wake', '86400s'), ('reminder', '3600s'),
                          ('given', '3600s'), ('remove', '86400s')):
            self.assertEqual(rules.message(TOKEN, kind)['message']['android']['ttl'], ttl, kind)

    def test_a_removal_outlives_every_day_long_alert_it_takes_away(self):
        # Owner's review of #418: a phone offline 2 to 24 hours must get the removal with the alert, never the alert alone.
        remove = rules.message(TOKEN, 'remove', mark='m1', seq=2)['message']['android']
        for kind in ('approval', 'verify', 'returned', 'approve_on_phone'):
            self.assertGreaterEqual(int(remove['ttl'][:-1]), int(rules.message(TOKEN, kind)['message']['android']['ttl'][:-1]), kind)
        self.assertNotIn('collapse_key', remove, 'each removal names its own alert, so none is collapsed away')

    def test_a_try_for_a_decision_made_meanwhile_is_dropped_and_the_service_told_of_the_outcome(self):
        service = mock.Mock()
        with mock.patch.object(sender, '_service', return_value=service):
            self.deliver(Answer(503), record='REC-1')
            self.assertTrue(sender.pending('REC-1'))
            service.still_waits.return_value = False
            later(minutes=1)
            self.run_due()
            self.assertEqual((self.posts[1:], self.kept()), ([], []), 'decided: nothing sent, nothing kept')
            service.still_waits.return_value = True
            self.deliver(Answer(503), record='REC-2')
            later(minutes=1)
            self.run_due(Answer(200, {}))
            service.reached.assert_called_once_with('REC-2')
            self.deliver(Answer(503), record='REC-3')
            later(minutes=1)
            self.run_due(Answer(400))
            service.not_reached.assert_called_once_with('REC-3')

    def test_the_watchdog_reports_stuck_growing_and_given_up_sends_once_without_content(self):
        fake.conf['cloud_features'] = {'admin_alerts': False}   # no inbox here: the Error Log
        unsent = [0]
        patch = mock.patch.object(sender, '_service', return_value=mock.Mock(
            unsent=lambda minutes: unsent[0], still_waits=lambda name: True))
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(sender.watchdog(), [])
        self.assertEqual([t for t, _ in site.logged], ['Phone alerts use the short queue'])
        self.deliver(Answer(503))
        self.deliver(Answer(503))
        later(minutes=15)                        # no worker took the tries
        problems = sender.watchdog()
        self.assertIn('2 phone alert(s) are more than', problems[0])
        site.sends.pop(next(iter(site.sends)))   # a count changes: the same kinds, so no second entry
        self.assertIn('1 phone alert(s)', sender.watchdog()[0])
        self.assertEqual([t for t, _ in site.logged].count('Phone alerts are not going out'), 1, 'logged once')
        unsent[0] = 2                            # decisions not sent at all for 10 minutes: a new kind of problem
        self.assertIn('without being sent', sender.watchdog()[1])
        self.assertEqual([t for t, _ in site.logged].count('Phone alerts are not going out'), 2)
        unsent[0] = 0
        site.__init__()
        site.cache[sender.CACHE_KEY] = ['access', 10 ** 12]
        for _ in range(3):
            api.register_device(TOKEN)
            self.deliver(Answer(503))
            sender.watchdog()
        self.assertIn('grew over the last three checks', site.logged[-1][1])
        self.assertNotIn('asha', str(site.logged))
        # given up: counted only for a decision or work (a record), and said what they are
        site.sends.clear()
        site.sends['PS-9'] = dict(state='failed', record=None, modified=NOW[0])
        self.assertEqual(sender.watchdog(), [])
        site.sends['PS-9']['record'] = 'REC-9'
        self.assertIn('for a decision or work', sender.watchdog()[0])
        site.cache[sender.WORKER_KEY] = [0, 0, sender.time.time()]
        fake.conf['workers'] = {'push': {}}
        sender.watchdog()
        self.assertIn('no worker listens', site.logged[-1][1])
        site.cache[sender.WORKER_KEY] = [1, 0, sender.time.time()]
        sender.watchdog()
        self.assertIsNone(site.cache.get(sender.WATCH_KEY + ':push-queue'), 'set up: resolved')

    def rq(self, prefix='b7f2c9'):
        """A fake `frappe.utils.background_jobs`: queue names made by its own `generate_qname`, never assumed."""
        jobs = types.ModuleType('frappe.utils.background_jobs')
        jobs.generate_qname = lambda queue_type: f'{prefix}:{queue_type}'
        return jobs

    def test_a_named_push_queue_is_used_only_while_a_worker_listens_on_it(self):
        fake.conf['workers'] = {'push': {'timeout': 120}}
        jobs, clock = self.rq(), [1000.0]
        listening = [[jobs.generate_qname('short'), 'other-bench:push']]   # another bench's push worker
        asked = []
        jobs.get_workers = lambda: asked.append(1) or [mock.Mock(queue_names=lambda: listening[0])]
        with mock.patch.dict(sys.modules, {'frappe.utils.background_jobs': jobs}), \
                mock.patch.object(sender.time, 'time', lambda: clock[0]):
            self.assertEqual(sender.queue(), 'short', 'named, but no worker: alerts would wait forever')
            listening[0] = [jobs.generate_qname('push')]
            self.assertEqual(sender.queue(), 'short', 'RQ is asked at most once a minute')
            clock[0] += 61
            self.assertEqual(sender.queue(), 'short', 'one reading against the choice does not switch yet')
            listening[0] = []
            clock[0] += 61
            self.assertEqual(sender.queue(), 'short', 'the worker list flickered: still short, the count starts over')
            listening[0] = [jobs.generate_qname('push')]
            for _ in range(2):
                clock[0] += 61
                sender.queue()
            self.assertEqual(sender.queue(), 'push', 'two readings in a row: switched')
            listening[0] = []
            clock[0] += 61
            self.assertEqual(sender.queue(), 'push', 'and back only after two readings in a row as well')
            clock[0] += 61
            self.assertEqual(sender.queue(), 'short')
        self.assertEqual(len(asked), 7)
        site.cache.pop(sender.WORKER_KEY)
        self.assertEqual(sender.queue(), 'short', 'RQ cannot be asked: short')

    def test_a_job_stranded_on_another_queue_is_moved_to_the_current_one(self):
        self.deliver(Answer(503))
        later(minutes=1)
        name = next(iter(site.sends))
        jobs = self.rq()
        waiting = mock.Mock(origin=jobs.generate_qname('push'), get_status=lambda: 'queued')
        jobs.get_job = lambda job_id: waiting if job_id == f'mobile_push_send:{name}' else None
        with mock.patch.dict(sys.modules, {'frappe.utils.background_jobs': jobs}):
            sender.sweep()                       # the push worker died: queue() is short now
            waiting.delete.assert_called_once_with()
            self.assertEqual(site.jobs[-1][1]['queue'], 'short')
            waiting.reset_mock()
            waiting.origin = jobs.generate_qname('short')   # already on the current queue: left alone
            sender.sweep()
            waiting.delete.assert_not_called()
            waiting.get_status = lambda: 'started'
            waiting.origin = jobs.generate_qname('push')    # running: never taken away
            sender.sweep()
            waiting.delete.assert_not_called()

    def test_the_watchdog_names_the_push_queue_whenever_it_is_listed(self):
        fake.conf['cloud_features'] = {'admin_alerts': False}
        fake.conf['workers'] = {'push': {}}
        site.cache[sender.WORKER_KEY] = [0, 0, sender.time.time()]        # listed, but its worker is dead
        with mock.patch.object(sender, '_service', return_value=mock.Mock(unsent=lambda minutes: 1)):
            self.assertIn('a worker runs for the "push" queue', sender.watchdog()[0])

    def test_a_try_after_the_phone_channel_was_switched_off_is_dropped_quietly(self):
        service = mock.Mock()
        with mock.patch.object(sender, '_service', return_value=service):
            self.deliver(Answer(503), record='REC-1')
            fake.conf['cloud_features'] = {'mobile_push': False}
            later(minutes=1)
            self.run_due()
        self.assertEqual((self.posts[1:], self.kept(), site.logged), ([], [], []))
        service.not_reached.assert_called_once_with('REC-1')

    def test_the_sweep_and_the_watchdog_are_scheduled(self):
        from erpnext_drive_integrations.mobile_push import hooks as push_hooks
        self.assertEqual(push_hooks.scheduler_events['cron'], {'* * * * *': [sender.JOB + 'sweep'],
                                                               '*/5 * * * *': [sender.JOB + 'watchdog']})


class CurrentPhone(unittest.TestCase):
    """P352 and P353 (#225, owner 21 December 2026): a retry goes to the person's current phone; Google's "address
    gone" removes only the phone whose address was tried; registering a phone makes the person's waiting retries due
    at once and says how many are waiting (a count only)."""
    setUp, answer, deliver, kept, run_due = (Retrying.setUp, Retrying.answer, Retrying.deliver, Retrying.kept,
                                             Retrying.run_due)

    def test_a_reinstall_between_the_first_send_and_the_retry_still_delivers_to_the_new_phone(self):
        self.deliver(Answer(503))
        api.register_device(OTHER)   # the app was reinstalled: a new address, the old phone's row is gone
        later(minutes=1)
        self.run_due(Answer(200, {}))
        self.assertEqual(self.posts[1]['message']['token'], OTHER)
        self.assertEqual(self.kept(), [], 'taken by Google on the new phone')

    def test_a_dead_answer_for_the_old_address_never_removes_the_new_phone(self):
        self.deliver(Answer(503))
        later(minutes=1)
        site.jobs.clear()
        sender.sweep()
        gone = Answer(404, {'error': {'details': [{'errorCode': 'UNREGISTERED'}]}})

        def post(url, json=None, headers=None, timeout=None):
            api.register_device(OTHER)   # the person registers a new phone while the old address is being tried
            return gone
        with mock.patch.object(sender, '_key', return_value=KEY), mock.patch.object(sender.requests, 'post', post):
            sender.resend(site.jobs[0][1]['name'])
        self.assertEqual([r['token'] for r in site.rows.values()], [OTHER], 'the new phone stays')

    def test_a_dead_answer_is_matched_by_the_tried_address_never_by_the_phone_record(self):
        api.register_device(OTHER)
        new = next(iter(site.rows))
        row = dict(user='asha@example.com', kind='approval', attempts=1, first_try=NOW[0], device=new,
                   token_hash=rules.token_hash(TOKEN), record=None, alert_id='a', message={})
        sender._settle(row, rules.DEAD, '404', None, NOW[0])
        self.assertIn(new, site.rows, 'an answer about the old address leaves the newer phone alone')

    def test_a_dead_answer_removes_the_phone_that_was_tried(self):
        self.deliver(Answer(503))
        later(minutes=1)
        self.run_due(Answer(404, {'error': {'details': [{'errorCode': 'UNREGISTERED'}]}}))
        self.assertEqual(site.rows, {})

    def test_without_an_enabled_phone_the_retry_is_dropped_as_before(self):
        self.deliver(Answer(503))
        for row in site.rows.values():
            row['enabled'] = 0
        later(minutes=1)
        self.run_due()
        self.assertEqual((self.posts[1:], self.kept()), ([], []))

    def test_registering_makes_my_waiting_retries_due_now_and_leaves_others_alone(self):
        self.deliver(Answer(503))
        mine = next(iter(site.sends))
        site.sends['PS-other'] = dict(site.sends[mine], user='ravi@example.com')
        site.sends['PS-given-up'] = dict(site.sends[mine], state='failed')
        waits = {name: row['next_try'] for name, row in site.sends.items()}
        later(seconds=2)
        site.jobs.clear()
        answer = api.register_device(OTHER)
        self.assertEqual(answer, {'ok': True, 'waiting': 1}, 'a count only: no names, amounts or documents')
        self.assertEqual(site.sends[mine]['next_try'], NOW[0])
        self.assertEqual(site.sends['PS-other']['next_try'], waits['PS-other'], "another person's retry is untouched")
        self.assertEqual(site.sends['PS-given-up']['next_try'], waits['PS-given-up'])
        self.assertEqual([(m, j['enqueue_after_commit']) for m, j in site.jobs], [(sender.JOB + 'sweep', True)])
        self.run_due(Answer(200, {}))
        self.assertEqual(self.posts[-1]['message']['token'], OTHER)

    def test_registering_the_same_address_again_keeps_the_wait_but_still_counts_it(self):
        self.deliver(Answer(503))
        mine = next(iter(site.sends))
        wait = site.sends[mine]['next_try']
        later(seconds=2)
        site.jobs.clear()
        self.assertEqual(api.register_device(TOKEN), {'ok': True, 'waiting': 1}, 'a cold start of the same phone')
        self.assertEqual(site.sends[mine]['next_try'], wait, "the growing wait and Google's Retry-After are kept")
        self.assertEqual(site.jobs, [])

    def test_registering_wakes_the_sends_before_removing_the_old_phone(self):
        self.deliver(Answer(503))
        order = []
        wake, delete = api._wake, site.delete_doc
        with mock.patch.object(api, '_wake', lambda *a: order.append('wake') or wake(*a)), \
                mock.patch.object(fake, 'delete_doc', lambda *a, **k: order.append('delete') or delete(*a, **k)):
            api.register_device(OTHER)
        self.assertEqual(order[:2], ['wake', 'delete'], 'the same lock order as resend: sends, then phones')

    def test_registering_with_nothing_waiting_says_none_and_queues_nothing(self):
        site.jobs.clear()
        self.assertEqual(api.register_device(OTHER), {'ok': True, 'waiting': 0})
        self.assertEqual(site.jobs, [])


if __name__ == '__main__':
    unittest.main()
