"""Mail alerts on the phone (P149; owner, 1 December 2026): the rules on the real module, the webhook on a fake site
with the real phone sender, and the mail server's set-up against a fake server.

Nothing about a message leaves the server: the phone gets the kind (`mail` or `read`), the mailbox's JMAP ID and the
sound only. Mailboxes may be shared (owner, 26 November 2026): everyone who reaches one is told.

The webhook's shape below is what the test mail server (Stalwart 1.1.1) sent on 1 December 2026 (register MAIL-8).
"""
import base64
import datetime
import hashlib
import hmac
import importlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.notifications import mail_rules as rules  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules  # noqa: E402

NOW = datetime.datetime(2026, 12, 1, 10, 0, 0)
STAMP = '2026-12-01T09:59:30Z'


def event(kind, created=STAMP, ident='17647792000001', **data):
    # As captured: id is a string of digits, createdAt is "YYYY-MM-DDTHH:MM:SSZ", data holds ints and strings.
    base = {'spanId': 42, 'elapsed': 3, 'listenerId': 'http', 'localPort': 8080, 'remoteIp': '192.0.2.9',
            'remotePort': 50000} if kind == rules.CALL else {}
    return {'id': ident, 'createdAt': created, 'type': kind, 'data': dict(base, **data)}


ACCOUNTS = [
    {'id': 'b', '@type': 'User', 'name': 'alex', 'emailAddress': 'alex@example.com', 'memberGroupIds': {'d': True}},
    {'id': 'c', '@type': 'User', 'name': 'sam', 'emailAddress': 'sam@example.com', 'memberGroupIds': {'d': True, 'e': False}},
    {'id': 'd', '@type': 'Group', 'name': 'office', 'emailAddress': 'office@example.com', 'memberGroupIds': {}},
    {'id': 'f', '@type': 'User', 'name': 'nobody', 'emailAddress': 'nobody@example.com'},
]


class Ids(unittest.TestCase):
    def test_the_mail_servers_numerals(self):
        # Seen on the test mail server: users 1 to 3 are b, c, d; the system account (u32 max) is d333333; a user's
        # event accountId converted this way equals its ID in x:Account/get.
        self.assertEqual([rules.jmap_id(n) for n in (0, 1, 2, 3, 31, 32)], ['a', 'b', 'c', 'd', '3', 'ba'])
        self.assertEqual(rules.jmap_id(4294967295), 'd333333')

    def test_only_whole_numbers(self):
        for bad in (-1, '3', 1.5, True, None):
            with self.assertRaises(rules.RuleError):
                rules.jmap_id(bad)

    def test_the_key_fingerprint_is_the_same_on_both_sides(self):
        spec = importlib.util.spec_from_file_location('boot_for_id', ROOT / 'integrations/mail/stalwart_bootstrap.py')
        boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(boot)
        self.assertEqual(boot.key_id('k' * 40), rules.key_id('k' * 40))
        self.assertEqual(len(rules.key_id('k' * 40)), 12)
        self.assertEqual(boot.ALERT_METHOD, '/api/method/' + rules.METHOD)


class Signature(unittest.TestCase):
    KEY = 'k' * 40

    def sign(self, body, key=KEY):
        return base64.b64encode(hmac.new(key.encode(), body, hashlib.sha256).digest()).decode()

    def test_the_servers_signature_with_the_current_or_previous_key(self):
        body = b'{"events":[]}'
        self.assertTrue(rules.signed([self.KEY], body, self.sign(body)))
        self.assertTrue(rules.signed(['n' * 40, self.KEY], body, self.sign(body)))

    def test_anything_else_is_refused_never_an_error(self):
        body = b'{"events":[]}'
        self.assertFalse(rules.signed([self.KEY], body, self.sign(body, 'x' * 40)))
        self.assertFalse(rules.signed([self.KEY], body + b' ', self.sign(body)))
        self.assertFalse(rules.signed([self.KEY], body, None))
        self.assertFalse(rules.signed([], body, self.sign(body)))
        self.assertFalse(rules.signed([''], body, self.sign(body, '')))
        self.assertFalse(rules.signed([self.KEY], body, 'ünïcödé=='))
        self.assertFalse(rules.signed([self.KEY], 'text', self.sign(body)))


class Events(unittest.TestCase):
    def test_only_new_mail_and_changes(self):
        batch = {'events': [event(rules.INGEST, ident='1', accountId=2, messageId='<private@x>', blobId='ab'),
                            event(rules.CALL, ident='2', accountId=3, command='Email/set'),
                            event(rules.CALL, ident='3', accountId=3, command='Email/get'),
                            event('message-ingest.spam', ident='4', accountId=4),
                            event('message-ingest.jmap-append', ident='5', accountId=5),
                            event('auth.success', ident='6', accountId=6)]}
        found, dropped = rules.events(batch, NOW, 360)
        self.assertEqual([(k, a, c) for _, k, a, c in found], [(rules.INGEST, 2, None), (rules.CALL, 3, 'Email/set')])
        self.assertEqual(dropped, 0)

    def test_old_future_and_repeated_events_are_dropped(self):
        batch = {'events': [event(rules.INGEST, created='2026-12-01T09:50:00Z', ident='1', accountId=2),
                            event(rules.INGEST, created='2026-12-01T10:05:00Z', ident='2', accountId=2),
                            event(rules.INGEST, created='not a time', ident='3', accountId=2),
                            event(rules.INGEST, ident='4', accountId=2),
                            event(rules.INGEST, ident='4', accountId=2)]}
        found, dropped = rules.events(batch, NOW, 360)
        self.assertEqual([key for key, *_ in found], ['4@' + STAMP])
        self.assertEqual(dropped, 3)             # too old, from the future, no time; the repeat is not counted
        self.assertEqual(rules.events(batch, NOW, 360, seen={'4@' + STAMP}), ([], 3))

    def test_a_broken_batch(self):
        for bad in (None, [], {'events': 'x'}):
            with self.assertRaises(rules.RuleError):
                rules.events(bad, NOW, 360)
        self.assertEqual(rules.events({'events': [event(rules.INGEST, accountId='2'), 'x']}, NOW, 360), ([], 0))


class Changes(unittest.TestCase):
    GROUPS = rules.shared_groups(ACCOUNTS, 50)

    def found(self, *items):
        return [(str(i), kind, account, command) for i, (kind, account, command) in enumerate(items)]

    def test_new_mail_goes_to_the_mailbox_that_received_it(self):
        self.assertEqual(rules.changes(self.found((rules.INGEST, 3, None)), self.GROUPS.get), [('mail', 'd')])

    def test_a_change_refreshes_the_callers_own_and_group_mailboxes(self):
        # jmap.method-call names the caller's account, not the mailbox it changed (seen on test), so every mailbox
        # the caller reaches is refreshed.
        found = self.found((rules.CALL, 1, 'Email/set'))
        self.assertEqual(rules.changes(found, self.GROUPS.get), [('read', 'b'), ('read', 'd')])

    def test_a_change_does_not_wake_a_large_group(self):
        big = ACCOUNTS + [{'id': 'u' + str(i), '@type': 'User', 'name': 'u' + str(i), 'memberGroupIds': {'d': True}}
                          for i in range(60)]
        self.assertEqual(rules.shared_groups(big, 50)['b'], [])
        self.assertEqual(rules.shared_groups(big, 100)['b'], ['d'])
        found = self.found((rules.CALL, 1, 'Email/set'))
        self.assertEqual(rules.changes(found, rules.shared_groups(big, 50).get), [('read', 'b')])

    def test_new_mail_wins_over_a_change(self):
        found = self.found((rules.CALL, 1, 'Email/set'), (rules.INGEST, 3, None))
        self.assertEqual(rules.changes(found, self.GROUPS.get), [('mail', 'd'), ('read', 'b')])


class Owners(unittest.TestCase):
    def test_a_shared_mailbox_reaches_every_member(self):
        table = rules.owners(ACCOUNTS, rules.logins_by_address(['alex@example.com', 'sam@example.com']))
        self.assertEqual(table['d'], ['alex@example.com', 'sam@example.com'])
        self.assertEqual(table['b'], ['alex@example.com'])
        self.assertEqual(table['f'], [])            # listed, nobody reaches it: no lookup at every event
        self.assertNotIn('e', table)

    def test_several_people_on_one_shared_login(self):
        logins = rules.logins_by_address(['p@example.org', 'q@example.org'],
                                         {'p@example.org': 'office@example.com', 'q@example.org': 'OFFICE'})
        self.assertEqual(rules.owners(ACCOUNTS, logins)['d'], ['p@example.org', 'q@example.org'])

    def test_only_enabled_users_count_from_the_private_table(self):
        logins = rules.logins_by_address(['alex@example.com'], {'alex@example.com': 'sam', 'left@example.com': 'office'})
        self.assertEqual(logins, {'alex@example.com': 'sam'})
        table = rules.owners(ACCOUNTS, logins)
        self.assertEqual(table['c'], ['alex@example.com'])
        self.assertEqual(table['b'], [])


class Settings(unittest.TestCase):
    def test_defaults_and_limits(self):
        self.assertEqual(rules.settings(), {'mail_read_every_seconds': 30, 'mail_sound_every_seconds': 60,
                                            'mail_max_age_seconds': 360, 'mail_owners_seconds': 600,
                                            'mail_group_max_members': 50})
        self.assertEqual(rules.setting('mail_sound_every_seconds', 0), 0)
        # A blank number field is stored as 0: where 0 is not allowed it means the default, never a refusal.
        self.assertEqual(rules.setting('mail_read_every_seconds', 0), 30)
        self.assertEqual(rules.setting('mail_group_max_members', '0'), 50)
        for name, bad in (('mail_read_every_seconds', 9), ('mail_read_every_seconds', 601), ('mail_max_age_seconds', 59),
                          ('mail_owners_seconds', 3601), ('mail_sound_every_seconds', 'x')):
            with self.assertRaises(rules.RuleError):
                rules.setting(name, bad)

    def test_the_page_carries_every_setting_with_its_default(self):
        page = json.loads((ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/'
                           'notification_service_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in page['fields']}
        self.assertEqual(fields['mail_alerts']['default'], '1')
        self.assertEqual(fields['mail_quiet_at_night']['default'], '1')
        for name, (default, _, _) in rules.LIMITS.items():
            self.assertEqual(fields[name]['default'], str(default), name)
            self.assertIn(name, page['field_order'])
        controller = (ROOT / 'erpnext_drive_integrations/notifications/doctype/notification_service_settings/'
                      'notification_service_settings.py').read_text(encoding='utf-8')
        self.assertIn('mail_rules.settings({name: self.get(name) for name in mail_rules.LIMITS})', controller)

    def test_the_migrate_writes_the_defaults_once(self):
        patches = (ROOT / 'erpnext_drive_integrations/patches.txt').read_text()
        self.assertIn('erpnext_drive_integrations.notifications.patches.mail_alert_defaults', patches)
        stored, written = {'mail_read_every_seconds': '45'}, {}
        fake = types.ModuleType('frappe')
        fake.db = types.SimpleNamespace(
            sql=lambda query, values: [[stored[values[1]]]] if values[1] in stored else [],
            set_single_value=lambda doctype, name, value: written.__setitem__(name, value))
        with mock.patch.dict(sys.modules, {'frappe': fake}):
            spec = importlib.util.spec_from_file_location(
                'mail_alert_defaults', ROOT / 'erpnext_drive_integrations/notifications/patches/mail_alert_defaults.py')
            patch = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(patch)
            patch.execute()
        self.assertEqual(written, {'mail_alerts': 1, 'mail_quiet_at_night': 1, 'mail_sound_every_seconds': 60,
                                   'mail_max_age_seconds': 360, 'mail_owners_seconds': 600,
                                   'mail_group_max_members': 50})

    def test_sound(self):
        self.assertEqual(rules.sound('mail', True), 'normal')
        self.assertEqual(rules.sound('mail', False), 'silent')
        self.assertEqual(rules.sound('mail', False, quiet_at_night=False), 'normal')
        self.assertEqual(rules.sound('mail', True, recently_sounded=True), 'silent')
        self.assertEqual(rules.sound('read', True), 'silent')


class Endpoint(unittest.TestCase):
    """The webhook as it runs: the real `mail`, `service` and phone `sender` modules on a fake frappe; only
    frappe.enqueue (the phone job) and the mail server's HTTP answer are faked."""
    KEY = 'w' * 40

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        folder = Path(self.dir.name)
        (folder / 'key').write_text(self.KEY)
        (folder / 'reader').write_text(json.dumps({'login': 'mail-alert-reader@example.com', 'secret': 'r' * 30}))
        self.jobs, self.cache, self.account_calls = [], {}, []
        self.pending, self.committed = [], []          # database writes of the request, and those that stayed
        self.users = ['alex@example.com', 'sam@example.com']
        test = self

        class Throw(Exception):
            pass
        fake = types.ModuleType('frappe')
        fake.conf = {'cloud_mail_alerts': {'signature_key_file': str(folder / 'key'), 'jmap_url': 'http://mail.internal',
                                           'account_reader_file': str(folder / 'reader')},
                     'cloud_features': {}, 'mobile_push_fcm_key_file': '/not/read/here'}
        fake.whitelist = lambda **_: (lambda f: f)
        fake._ = lambda s: s
        fake.PermissionError, fake.ValidationError = type('P', (Throw,), {}), type('V', (Throw,), {})
        fake.session = types.SimpleNamespace(user='Guest')

        def throw(message, kind=Throw):
            raise kind(message)
        fake.throw = throw
        fake.log_error = lambda title, text=None: test.pending.append(('Error Log', title, text))
        test.settings = {'mail_alerts': 1, 'mail_quiet_at_night': 1}
        fake.get_cached_doc = lambda name: test.settings
        fake.get_all = lambda doctype, **k: list(test.users)
        fake.enqueue = lambda method, **kwargs: test.jobs.append((method, kwargs))
        def cache_set(key, value, ex=None, nx=False):
            if nx and key in test.cache:
                return None
            test.cache[key] = value
            return True

        def incr(key):
            test.cache[key] = int(test.cache.get(key) or 0) + 1
            return test.cache[key]
        fake.cache = types.SimpleNamespace(get_value=lambda k: test.cache.get(k),
                                           set_value=lambda k, v, expires_in_sec=None: test.cache.__setitem__(k, v),
                                           set=cache_set, make_key=lambda k: 'site1|' + k, incr=incr,
                                           expire=lambda k, seconds: True)
        fake.local = types.SimpleNamespace(response={})

        class Doc(dict):
            __getattr__ = dict.get

            def insert(self, ignore_permissions=False):
                test.pending.append((self['doctype'], self['alert_key'], self['severity']))
                return self
        fake.get_doc = lambda value: Doc(value)
        fake.db = types.SimpleNamespace(get_value=lambda *a, **k: None, set_value=lambda *a, **k: None)
        fake.sendmail = lambda **k: test.pending.append(('mail',))
        fake.request = types.SimpleNamespace(get_data=lambda cache=False: test.body)
        fake.get_request_header = lambda name: test.signature if name == 'X-Signature' else None
        utils = types.ModuleType('frappe.utils')
        utils.now_datetime = lambda: datetime.datetime(2026, 12, 1, 15, 30)   # site time, inside the day window
        utils.add_days = lambda d, n: d
        utils.escape_html = lambda v: v
        utils.get_url = lambda path='': path
        limiter = types.ModuleType('frappe.rate_limiter')
        limiter.rate_limit = lambda **_: (lambda f: f)
        patch = mock.patch.dict(sys.modules, {'frappe': fake, 'frappe.utils': utils, 'frappe.rate_limiter': limiter})
        patch.start()
        self.addCleanup(patch.stop)
        import erpnext_drive_integrations.notifications as package
        import erpnext_drive_integrations.mobile_push as push_package
        import erpnext_drive_integrations.admin_alerts as inbox_package

        def forget():
            for pkg, names in ((package, ('service', 'mail')), (push_package, ('sender',)), (inbox_package, ('api',))):
                for name in names:
                    sys.modules.pop(pkg.__name__ + '.' + name, None)
                    pkg.__dict__.pop(name, None)
        forget()
        self.addCleanup(forget)
        self.mail = importlib.import_module('erpnext_drive_integrations.notifications.mail')
        self.fake = fake

        class Answer:
            def __init__(self, data):
                self.data = data

            def read(self):
                return self.data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(request, timeout=None):
            test.account_calls.append((request.full_url, request.get_header('Authorization')))
            return Answer(json.dumps({'methodResponses': [['x:Account/get', {'list': ACCOUNTS}, 'a']]}).encode())
        patch_url = mock.patch.object(self.mail.urllib.request, 'urlopen', urlopen)
        patch_url.start()
        self.addCleanup(patch_url.stop)
        clock = mock.patch.object(self.mail, 'datetime', types.SimpleNamespace(
            datetime=types.SimpleNamespace(now=lambda tz=None: NOW.replace(tzinfo=tz)), timezone=datetime.timezone))
        clock.start()
        self.addCleanup(clock.stop)

    def request(self):
        """One web request as Frappe runs it: the writes stay only when the method returns; a raise rolls them back."""
        self.pending, self.fake.local.response = [], {}
        try:
            answer = self.mail.stalwart_events()
        except Exception:
            self.pending = []
            raise
        self.committed += self.pending
        return answer

    def post(self, events, key=None, raw=None):
        self.body = raw if raw is not None else json.dumps({'events': events}).encode()
        self.signature = base64.b64encode(hmac.new((key or self.KEY).encode(), self.body, hashlib.sha256).digest()).decode()
        return self.request()

    def status(self):
        return self.fake.local.response.get('http_status_code', 200)

    def inbox(self):
        return [w for w in self.committed if w[0] == 'System Alert']

    def logs(self):
        return [w[1:] for w in self.committed if w[0] == 'Error Log']

    def sent(self):
        return [(kw['kind'], kw['users'], kw['marks'], kw['extra']) for _, kw in self.jobs]

    def test_new_mail_in_a_shared_mailbox_reaches_every_member_without_content(self):
        self.assertEqual(self.post([event(rules.INGEST, accountId=3, messageId='<m@x>')]), {'alerts': 1})
        self.assertEqual(self.sent(), [('mail', self.users, {u: 'd' for u in self.users}, {'sound': 'normal'})])
        self.assertEqual(self.status(), 200)
        self.assertEqual(self.jobs[0][0], 'erpnext_drive_integrations.mobile_push.sender.deliver')
        # What a phone would get from Google, built by the real message rule: nothing but these four fields.
        kind, users, marks, extra = self.sent()[0]
        message = push_rules.message('t' * 120, kind, None, marks[users[0]], extra)
        self.assertEqual(set(message['message']['data']), {'v', 'kind', 'mark', 'sound'})
        self.assertEqual(message['message']['android']['priority'], 'HIGH')
        quiet = push_rules.message('t' * 120, 'read', None, 'd', {'sound': 'silent'})
        self.assertEqual(quiet['message']['android']['priority'], 'NORMAL', 'a read shows nothing: normal priority')
        self.assertNotIn('@x', json.dumps(message))
        # The account list is read with the reader's login, from the reader file.
        url, auth = self.account_calls[0]
        self.assertEqual(url, 'http://mail.internal/jmap')
        self.assertEqual(base64.b64decode(auth.split()[1]).decode(), 'mail-alert-reader@example.com:' + 'r' * 30)

    def test_a_change_refreshes_silently_once_per_interval(self):
        self.post([event(rules.CALL, ident='1', accountId=1, command='Email/set')])
        self.post([event(rules.CALL, ident='2', accountId=1, command='Email/set')])
        read = {'sound': 'silent', 'what': 'mail'}  # ML-A1: the phone clears its mail alert
        self.assertEqual([(k, u, x) for k, u, _, x in self.sent()],
                         [('read', ['alex@example.com'], read), ('read', self.users, read)])
        message = push_rules.message('t' * 120, 'read', None, 'd', read)['message']['data']
        self.assertEqual((message['kind'], message['what']), ('read', 'mail'), 'the field reaches the phone')

    def test_sound_at_most_once_a_minute_per_mailbox(self):
        self.post([event(rules.INGEST, ident='1', accountId=3)])
        self.post([event(rules.INGEST, ident='2', accountId=3)])
        self.assertEqual([x for *_, x in self.sent()], [{'sound': 'normal'}, {'sound': 'silent'}])

    def test_a_replayed_event_is_dropped(self):
        batch = [event(rules.INGEST, ident='7', accountId=3)]
        self.assertEqual(self.post(batch), {'alerts': 1})
        self.assertEqual(self.post(batch), {'alerts': 0})
        self.assertEqual(self.post([event(rules.INGEST, created='2026-12-01T09:40:00Z', ident='8', accountId=3)]),
                         {'alerts': 0})

    def test_unsigned_is_refused_counted_and_the_inbox_alert_is_kept(self):
        # Answered 403 without raising, so the request's writes stay: with a raise Frappe would roll back the inbox
        # alert and the log (the real admin inbox module writes the alert here).
        for _ in range(7):
            self.assertEqual(self.post([event(rules.INGEST, accountId=3)], key='z' * 40), {'alerts': 0, 'error': 'not signed'})
            self.assertEqual(self.status(), 403)
        self.assertEqual(self.jobs, [])
        self.assertEqual(self.inbox(), [('System Alert', 'mail-alerts:signature-refused', 'warning')])

    def test_a_missing_key_file_is_logged_and_the_log_is_kept(self):
        self.fake.conf['cloud_mail_alerts']['signature_key_file'] = str(Path(self.dir.name) / 'gone')
        self.post([event(rules.INGEST, accountId=3)])
        self.assertEqual(self.status(), 403)
        self.assertEqual(self.logs(), [('Mail alerts', 'Mail alerts: the file named by signature_key_file could not be read.')])

    def test_a_non_ascii_signature_is_refused_not_an_error(self):
        self.body = b'{"events":[]}'
        self.signature = 'ŝïġñ'
        self.assertEqual(self.request()['error'], 'not signed')
        self.assertEqual(self.status(), 403)

    def test_the_previous_key_still_works_during_a_change(self):
        (Path(self.dir.name) / 'old').write_text('o' * 40)
        self.fake.conf['cloud_mail_alerts']['previous_signature_key_file'] = str(Path(self.dir.name) / 'old')
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)], key='o' * 40), {'alerts': 1})

    def test_an_oversized_body_is_refused_unread(self):
        self.assertEqual(self.post(None, raw=b' ' * (rules.MAX_BODY + 1))['error'], 'too large')
        self.assertEqual(self.status(), 413)

    def test_events_that_are_all_too_old_point_at_the_clocks(self):
        for i in range(3):
            self.post([event(rules.INGEST, created='2026-12-01T09:00:00Z', ident=str(i), accountId=3)])
        self.assertEqual(self.jobs, [])
        self.assertIn(('Mail alerts', "Mail alerts: every event of a batch was older than its limit; check both servers' clocks."),
                      self.logs())
        self.assertEqual(self.inbox(), [('System Alert', 'mail-alerts:clock-drift', 'warning')])

    def test_an_event_is_remembered_a_minute_past_its_age_limit(self):
        seen = {}

        def cache_set(key, value, ex=None, nx=False):
            seen[key] = ex
            return True
        self.fake.cache.set = cache_set
        self.post([event(rules.INGEST, ident='9', accountId=3)])
        self.assertEqual(seen['site1|cloud_mail_alerts:event:9@' + STAMP], 360 + 61)

    def test_an_unknown_mailbox_refreshes_the_list_at_most_once_a_minute(self):
        self.post([event(rules.INGEST, ident='1', accountId=3)])
        self.assertEqual(len(self.account_calls), 1)
        self.post([event(rules.INGEST, ident='2', accountId=9)])
        self.post([event(rules.INGEST, ident='3', accountId=9)])
        self.assertEqual(len(self.account_calls), 2)

    def test_switched_off_answers_ignored(self):
        self.settings['mail_alerts'] = 0
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)]), {'alerts': 0, 'ignored': True})
        self.settings['mail_alerts'] = 1
        self.fake.conf['cloud_features'] = {'mail_alerts': False}
        self.assertEqual(self.status(), 200)
        self.assertEqual(self.post([event(rules.INGEST, accountId=3)]), {'alerts': 0, 'ignored': True})
        self.assertEqual(self.jobs, [])

    def test_a_failure_is_logged_as_a_fixed_text_once(self):
        def broken(request, timeout=None):
            raise RuntimeError('secret-looking detail')
        with mock.patch.object(self.mail.urllib.request, 'urlopen', broken):
            self.assertEqual(self.post([event(rules.INGEST, ident='1', accountId=3)]), {'alerts': 0})
            self.assertEqual(self.post([event(rules.INGEST, ident='2', accountId=3)]), {'alerts': 0})
        self.assertEqual(self.logs(), [('Mail alerts', 'Mail alerts failed (RuntimeError).')])


class Webhook(unittest.TestCase):
    """stalwart_bootstrap's webhook and reader against a fake mail server."""
    URL = 'http://erp:8000/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events'

    def setUp(self):
        spec = importlib.util.spec_from_file_location('stalwart_bootstrap', ROOT / 'integrations/mail/stalwart_bootstrap.py')
        self.boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.boot)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.key = Path(self.dir.name) / 'key'
        self.key.write_text('s' * 40)

    def client(self, hooks=(), passwords=()):
        calls, state = [], {'hooks': list(hooks), 'passwords': list(passwords)}

        class Fake:
            url = 'http://mail.internal'

            def call(self, method, arguments):
                calls.append((method, arguments))
                if method == 'x:WebHook/get':
                    return {'list': state['hooks']}
                if method == 'x:AppPassword/get':
                    return {'list': state['passwords']}
                if method == 'x:Account/set' and 'create' in arguments:
                    return {'created': {'reader': {'id': 'r'}}}
                if method == 'x:AppPassword/set' and 'create' in arguments:
                    state['passwords'] = [{'id': 'p2'}]
                    return {'created': {'reader': {'id': 'p2', 'secret': 'generated'}}}
                return {}
        return Fake(), calls

    def alerts(self, **more):
        return dict({'url': self.URL, 'site': 'erp.example.com', 'signature_key_file': str(self.key),
                     'reader_file': str(Path(self.dir.name) / 'out' / 'reader.json')}, **more)

    def test_made_once_then_kept_and_a_new_key_counts_as_a_change(self):
        client, calls = self.client()
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))
        made = calls[-1][1]['create']['alerts']
        self.assertEqual(made['events'], {'message-ingest.ham': True, 'jmap.method-call': True})
        self.assertEqual(made['eventsPolicy'], 'include')
        self.assertEqual(made['httpHeaders'], {'X-Cloud-Webhook': 'mail-alerts', 'X-Cloud-Key-Id': rules.key_id('s' * 40),
                                               'X-Frappe-Site-Name': 'erp.example.com'})
        stored = {k: v for k, v in made.items() if k != 'signatureKey'}
        stored['id'] = 'w1'
        client, calls = self.client([stored])
        self.assertFalse(self.boot.alert_webhook(client, self.alerts()))
        self.key.write_text('t' * 40)
        client, calls = self.client([stored])
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))

    def test_one_webhook_only_copies_are_removed(self):
        ours = {'id': 'w1', 'url': self.URL, 'httpHeaders': {'X-Cloud-Webhook': 'mail-alerts'}}
        copy = {'id': 'w2', 'url': 'https://erp.example.net' + self.boot.ALERT_METHOD, 'httpHeaders': {}}
        other = {'id': 'w3', 'url': 'https://elsewhere.example.com/hook', 'httpHeaders': {}}
        client, calls = self.client([ours, copy, other])
        self.assertTrue(self.boot.alert_webhook(client, self.alerts()))
        self.assertIn(('x:WebHook/set', {'destroy': ['w2']}), calls)
        self.assertIn('w1', calls[-1][1]['update'])

    def test_refuses_a_short_key_or_another_address(self):
        client, _ = self.client()
        self.key.write_text('short')
        with self.assertRaises(ValueError):
            self.boot.alert_webhook(client, self.alerts())
        self.key.write_text('s' * 40)
        for url in ('https://elsewhere.example.com/hook', self.URL + '/x', self.URL.replace('stalwart_events', 'other'),
                    'http://erp:8000/api/method/x?' + self.boot.ALERT_METHOD):
            with self.assertRaises(ValueError):
                self.boot.alert_webhook(client, self.alerts(url=url))

    def test_the_reader_is_made_with_list_only_rights_and_kept(self):
        client, calls = self.client()
        profile = {'mail_domain': 'example.com'}
        self.assertTrue(self.boot.alert_reader(client, profile, self.alerts(), 'dom', {}))
        account = next(a for m, a in calls if m == 'x:Account/set')['create']['reader']
        self.assertEqual(account['permissions'], {'@type': 'Replace', 'disabledPermissions': {},
                                                  'enabledPermissions': dict.fromkeys(
                                                      ('authenticate', 'sysAccountGet', 'sysMailingListGet', 'sysDomainGet'), True)})
        self.assertEqual(account['roles'], {'@type': 'Custom', 'roleIds': {}})
        written = json.loads((Path(self.dir.name) / 'out' / 'reader.json').read_text())
        self.assertEqual((written['login'], written['secret'], written['credential_id']),
                         ('mail-alert-reader@example.com', 'generated', 'p2'))
        # A rerun keeps it only when signing in with it works; otherwise every app password is replaced.
        tried = []
        with mock.patch.object(self.boot, 'reader_works', lambda url, login, secret: tried.append(login) or True):
            client, calls = self.client(passwords=[{'id': 'p2'}])
            self.assertFalse(self.boot.alert_reader(client, profile, self.alerts(), 'dom',
                                                    {'mail-alert-reader': {'id': 'r', '@type': 'User'}}))
        self.assertEqual(tried, ['mail-alert-reader@example.com'])
        self.assertFalse(any(m == 'x:AppPassword/set' for m, _ in calls))
        with mock.patch.object(self.boot, 'reader_works', lambda url, login, secret: False):
            client, calls = self.client(passwords=[{'id': 'p2'}, {'id': 'p9'}])
            self.assertTrue(self.boot.alert_reader(client, profile, self.alerts(), 'dom',
                                                   {'mail-alert-reader': {'id': 'r', '@type': 'User'}}))
        self.assertIn(('x:AppPassword/set', {'accountId': 'r', 'destroy': ['p2', 'p9']}), calls)

    def test_production_needs_the_readers_networks(self):
        client, _ = self.client()
        with self.assertRaises(ValueError):
            self.boot.alert_reader(client, {'mail_domain': 'example.com', 'tier': 'production'}, self.alerts(), 'dom', {})
        self.assertTrue(self.boot.alert_reader(client, {'mail_domain': 'example.com', 'tier': 'production'},
                                               self.alerts(reader_networks=['192.0.2.20']), 'dom', {}))

    def test_the_reader_file_never_lands_in_the_repository(self):
        client, _ = self.client()
        with self.assertRaises(ValueError):
            self.boot.alert_reader(client, {'mail_domain': 'example.com'},
                                   self.alerts(reader_file=str(ROOT / 'reader.json')), 'dom', {})

    def test_the_test_clean_up_spares_the_reader(self):
        source = (ROOT / 'integrations/mail/stalwart_bootstrap.py').read_text(encoding='utf-8')
        self.assertIn("if row.get('@type')=='User' and row.get('name')!=READER}", source)


class Routes(unittest.TestCase):
    def test_the_webhook_is_on_the_private_entry_point_only(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-alert-report.yaml').read_text())['http']
        router = http['routers']['mail-alert-webhook']
        self.assertEqual(router['entryPoints'], ['mailprivate'])
        self.assertEqual(router['middlewares'], ['mail-alert-source', 'cloud-alert-report-clean'])
        self.assertEqual(http['middlewares']['mail-alert-source']['ipAllowList']['sourceRange'], ['192.0.2.10/32'],
                         'a placeholder that reaches nothing until the mail server source is filled in')
        self.assertIn('Path(`/api/method/' + rules.METHOD + '`)', router['rule'])
        self.assertIn('Method(`POST`)', router['rule'])
        for f in (ROOT / 'deployment/config/proxy').glob('*.y*ml'):
            if f.name != 'cloud-alert-report.yaml':
                self.assertNotIn(rules.METHOD, f.read_text(), f.name)

    def test_the_test_ingress_serves_the_webhook_to_private_networks_only_and_the_page_without_sign_in(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        from prepare_ingress import prepare as ingress
        hosts = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
                 for name in ['erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond']}
        http = ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated'})['http']
        self.assertFalse([n for n, r in http['routers'].items() if rules.METHOD in r['rule']],
                         'without the mail server source the route is left out')
        http = ingress(ROOT, {'hosts': hosts, 'ingress_prefix': 'isolated', 'mail_alert_sources': ['172.30.5.2']})['http']
        hook = [(n, r) for n, r in http['routers'].items() if rules.METHOD in r['rule']]
        self.assertEqual([n for n, _ in hook], ['isolated-mail-alert-webhook'])
        self.assertEqual(hook[0][1]['middlewares'], ['isolated-mail-alert-source', 'isolated-cloud-alert-report-clean'])
        self.assertEqual(http['middlewares']['isolated-mail-alert-source']['ipAllowList']['sourceRange'], ['172.30.5.2/32'])
        self.assertNotIn('172.30.5.2/32', http['middlewares']['isolated-private-admin']['ipAllowList']['sourceRange'])
        self.assertGreater(hook[0][1]['priority'], http['routers']['isolated-erp']['priority'])
        pkce = http['routers']['isolated-signin-mail-pkce']
        self.assertEqual(pkce['rule'], signin_pkce.rule('test-sso.example.net', 'test-office-mail'))
        self.assertEqual(pkce['middlewares'], ['isolated-signin-refused'])
        self.assertEqual(http['middlewares']['isolated-signin-refused']['ipAllowList']['sourceRange'], ['127.0.0.1/32'])
        self.assertIn('Path(`/mail-signed-in`)', http['routers']['isolated-erp-bootstrap']['rule'])

    def test_the_return_page_needs_no_sign_in_and_drops_the_answer(self):
        self.assertEqual((ROOT / 'deployment/config/proxy/identity-apps.yaml').read_text().count('Path(`/mail-signed-in`)'), 2)
        self.assertIn("'Path(`/mail-signed-in`)'", (ROOT / 'tools/prepare_ingress.py').read_text())
        page = (ROOT / 'erpnext_drive_integrations/www/mail_signed_in.html').read_text(encoding='utf-8')
        self.assertIn("history.replaceState(null,'',location.pathname)", page)
        self.assertIn('no-referrer', page)
        hooks = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text()
        self.assertIn("{'from_route':'/mail-signed-in','to_route':'mail_signed_in'}", hooks)



sys.path.insert(0, str(ROOT / 'tools'))
import signin_pkce  # noqa: E402


class SignInPkce(unittest.TestCase):
    """The proxy's PKCE rule for the mail client (AUTHENTIK-15), evaluated the way Traefik's matchers read a request:
    the query parsed like Go's url.ParseQuery (pairs with ';' skipped, %-escapes and '+' decoded), Query true when any
    value equals, QueryRegexp true when any value matches. authentik (Django) keeps the LAST value of a parameter."""
    CHALLENGE = 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'

    @staticmethod
    def query(raw):
        import urllib.parse
        values = {}
        for pair in raw.split('&'):
            if not pair or ';' in pair:
                continue
            key, _, value = pair.partition('=')
            values.setdefault(urllib.parse.unquote_plus(key), []).append(urllib.parse.unquote_plus(value))
        return values

    def refused(self, raw, method='GET', client='office-mail'):
        import re
        q = self.query(raw)
        has = lambda key, value: value in q.get(key, [])
        matches = lambda key, pattern: any(re.search(pattern, v) for v in q.get(key, []))
        if method not in ('GET', 'HEAD'):
            return True
        if not has('client_id', client):
            return False
        return (not has('code_challenge_method', 'S256') or matches('code_challenge_method', signin_pkce.NOT_S256)
                or not matches('code_challenge', signin_pkce.CHALLENGE) or matches('code_challenge', signin_pkce.NOT_CHALLENGE))

    def base(self, **more):
        import urllib.parse
        return urllib.parse.urlencode(dict({'client_id': 'office-mail', 'response_type': 'code', 'state': 's',
                                            'redirect_uri': 'https://erp.example.com/mail-signed-in'}, **more))

    def test_the_webmail_and_the_app_pass(self):
        # Our webmail (Bulwark overlay, login/page.tsx) sends code_challenge and code_challenge_method=S256.
        self.assertFalse(self.refused(self.base(code_challenge=self.CHALLENGE, code_challenge_method='S256')))
        self.assertFalse(self.refused(self.base(code_challenge=self.CHALLENGE, code_challenge_method='S256'), 'HEAD'))

    def test_without_s256_it_is_refused(self):
        for extra in ({}, {'code_challenge': self.CHALLENGE}, {'code_challenge': self.CHALLENGE, 'code_challenge_method': 'plain'},
                      {'code_challenge_method': 'S256'}, {'code_challenge': 'short', 'code_challenge_method': 'S256'},
                      {'code_challenge': self.CHALLENGE, 'code_challenge_method': 's256'},
                      {'code_challenge': self.CHALLENGE, 'code_challenge_method': 'S256 '},
                      {'code_challenge': self.CHALLENGE + '!', 'code_challenge_method': 'S256'},
                      {'code_challenge': self.CHALLENGE, 'Code_Challenge_Method': 'S256'}):
            self.assertTrue(self.refused(self.base(**extra)), extra)

    def test_a_second_copy_is_refused_whichever_comes_last(self):
        good = self.base(code_challenge=self.CHALLENGE, code_challenge_method='S256')
        for extra in ('&code_challenge_method=plain', '&code_challenge=', '&code_challenge_method=', '&code_challenge=x'):
            self.assertTrue(self.refused(good + extra), extra)
            self.assertTrue(self.refused(extra.lstrip('&') + '&' + good), extra)

    def test_escapes_are_read_as_authentik_reads_them(self):
        self.assertFalse(self.refused('client_id=office%2Dmail&code_challenge=' + self.CHALLENGE + '&code_challenge_method=S%32%35%36'))
        self.assertTrue(self.refused('client_id=office%2Dmail&code_challenge=' + self.CHALLENGE + '&code_challenge_method=pl%61in'))

    def test_a_form_post_is_refused_for_every_client(self):
        self.assertTrue(self.refused('', 'POST'))
        self.assertTrue(self.refused('client_id=office-web', 'POST'))

    def test_other_clients_are_not_touched(self):
        self.assertFalse(self.refused('client_id=office-web&response_type=code'))

    def test_the_production_route_is_the_same_rule(self):
        import yaml
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/authentik.yaml').read_text())['http']
        router = http['routers']['authentik-mail-pkce']
        self.assertEqual(router['rule'], signin_pkce.rule('sso.example.com', 'office-mail'))
        self.assertEqual(router['middlewares'], ['authentik-refused'])
        self.assertEqual(http['middlewares']['authentik-refused']['ipAllowList']['sourceRange'], ['127.0.0.1/32'])
        self.assertGreater(router['priority'], 0)

    def test_the_builder_refuses_a_strange_host_or_client(self):
        for host, client in (('sso.example.com`) || Host(`x', 'office-mail'), ('sso.example.com', 'office`mail')):
            with self.assertRaises(ValueError):
                signin_pkce.rule(host, client)


if __name__ == '__main__':
    unittest.main()
