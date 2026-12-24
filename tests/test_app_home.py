"""The app home (phone_app/home.py): one answer per person with Cockpit, the Inbox and the bell, from the calls the
phone already uses. These checks fail if one person could see another's rows, from the data or from the cache; if
an unchanged part came back in full or a changed one as unchanged; if a change left a kept answer in use; if an
amount were counted; if the message to the phone carried anything but its kind, went out more than once in its
window or lost a later change; or if the call is missing from the mobile contract. Frappe is faked; the module's own code is imported for real."""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='a@x')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'UniqueValidationError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
fake.throw = lambda message, exc=None: (_ for _ in ()).throw((exc or fake.ValidationError)(message))
fake.log_error = lambda title=None, **_: None
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: None
utils.add_days = lambda value, days: value
utils.add_to_date = lambda value, hours=0: value
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils})

# The Inbox's own call, as the phone asks it: the signed-in person's waiting rows only.
WAITING = {'a@x': [{'docname': 'A-1'}], 'b@x': [{'docname': 'B-1'}]}
inbox = types.ModuleType('erpnext_drive_integrations.notifications.api')
inbox.waiting = lambda: {'count': len(WAITING[fake.session.user]), 'items': list(WAITING[fake.session.user])}
sys.modules[inbox.__name__] = inbox

from erpnext_drive_integrations.custom_hr import contract  # noqa: E402
from erpnext_drive_integrations.mobile_push import rules as push_rules  # noqa: E402
from erpnext_drive_integrations.notifications import service  # noqa: E402
from erpnext_drive_integrations.phone_app import api, cockpit_rules, home  # noqa: E402
from erpnext_drive_integrations.phone_app import hooks as phone_hooks  # noqa: E402


class Cache:
    """The system's cache: pickled values with their lifetime, Redis's own strings (set with nx and ex) and hashes."""
    def __init__(self):
        self.values, self.raw, self.ttl, self.hashes = {}, {}, {}, {}

    def get_value(self, key):
        return json.loads(self.values[key]) if key in self.values else None

    def set_value(self, key, value, expires_in_sec=None):
        self.values[key], self.ttl[key] = json.dumps(value), expires_in_sec

    def make_key(self, key):
        return 'site|' + key

    def get(self, key):
        value = self.raw.get(key)
        return value.encode() if isinstance(value, str) else value

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.raw:
            return None
        self.raw[key] = value
        return True

    def expire(self, prefix):
        for key in [k for k in self.values if k.startswith(prefix)]:
            del self.values[key]

    def hset(self, name, key, value):
        self.hashes.setdefault(name, {})[key] = value

    def hgetall(self, name):
        # Like Redis through Frappe: the hash keys come back as bytes.
        return {k.encode() if isinstance(k, str) else k: v for k, v in self.hashes.get(name, {}).items()}

    def hdel(self, name, key):
        self.hashes.get(name, {}).pop(key, None)


class Site:
    def __init__(self):
        self.cache, self.counts, self.after, self.jobs, self.logged = Cache(), [], [], [], []
        self.bell = {'a@x': 2, 'b@x': 0}
        self.failing = None

    def install(self):
        fake.cache = self.cache
        fake.db = types.SimpleNamespace(count=lambda doctype, filters: self.bell[filters['for_user']],
                                        after_commit=types.SimpleNamespace(add=self.after.append),
                                        set_value=lambda *a, **k: None, exists=lambda doctype, name=None: True)
        fake.get_attr = lambda path: self.get_result
        fake.enqueue = lambda method, **kwargs: self.jobs.append((method, kwargs))
        fake.log_error = lambda title=None, *a, **k: self.logged.append(title)
        fake.conf = {}

    def get_result(self, doc, filters):
        if self.failing:
            raise self.failing
        self.counts.append((fake.session.user, json.loads(doc)['name']))
        return {'a@x': 3, 'b@x': 7}[fake.session.user]


def card(name, function='Count', money=False):
    return {'name': name, 'label': name, 'type': 'Document Type', 'function': function, 'money': money,
            'call': cockpit_rules.GET_RESULT, 'args': {'doc': {'name': name}, 'filters': []}}


def cards(user):
    return {'cards': [card('Waiting'), card('Paid', 'Sum', money=True), card('Hours', 'Sum')], 'skipped': []}


class Home(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.site.install()
        for patch in (mock.patch.object(home.cockpit, 'cards', side_effect=cards),
                      mock.patch.object(api.crash, 'require_feature', lambda: None),
                      mock.patch.object(api.crash, 'require_user', lambda: fake.session.user)):
            patch.start()
            self.addCleanup(patch.stop)

    def as_user(self, user, versions=None):
        fake.session.user = user
        return api.app_home(versions)

    def test_one_answer_from_the_calls_the_phone_already_uses(self):
        answer = self.as_user('a@x')
        self.assertEqual(set(answer), {'cockpit', 'inbox', 'alerts', 'ttl_s'})
        self.assertEqual(answer['inbox']['items'], [{'docname': 'A-1'}])
        self.assertEqual(answer['alerts']['unread'], 2)
        for part in home.PARTS:
            self.assertRegex(answer[part]['version'], r'^[0-9a-f]{16}$')

    def test_only_a_count_carries_a_figure(self):
        waiting, paid, hours = self.as_user('a@x')['cockpit']['cards']
        self.assertEqual(waiting['value'], 3)
        self.assertNotIn('value', paid, 'an amount is never counted here nor kept in the cache')
        self.assertNotIn('value', hours, 'a sum without a currency neither: only Count')
        self.assertEqual(self.site.counts, [('a@x', 'Waiting')])

    def test_a_person_never_sees_another_s_rows_nor_their_kept_answer(self):
        a = self.as_user('a@x')
        b = self.as_user('b@x')
        self.assertEqual(b['inbox']['items'], [{'docname': 'B-1'}])
        self.assertEqual(b['cockpit']['cards'][0]['value'], 7)
        self.assertEqual(b['alerts']['unread'], 0)
        self.assertNotIn('A-1', json.dumps(b))
        self.assertNotEqual(a['inbox']['version'], b['inbox']['version'])
        for user in ('a@x', 'b@x'):
            self.assertTrue(any(k.startswith(f'app_home:v1:own:{user}:') for k in self.site.cache.values))
            self.assertIn(f'app_home:v1:cockpit:{user}', self.site.cache.values)
        self.assertEqual(self.as_user('a@x')['inbox']['items'], [{'docname': 'A-1'}])
        self.assertEqual(self.as_user('b@x')['inbox']['items'], [{'docname': 'B-1'}])
        self.assertEqual(len(self.site.counts), 2, 'each counted once, then from the cache')

    def test_every_key_carries_the_format(self):
        self.as_user('a@x')
        home.changed(['a@x'])
        self.assertTrue(all(k.startswith('app_home:v1:') for k in self.site.cache.values))
        self.assertTrue(all(k.startswith('site|app_home:v1:') for k in self.site.cache.raw))

    def test_parts_the_phone_holds_come_back_unchanged_and_changed_ones_in_full(self):
        first = self.as_user('a@x')
        versions = {part: first[part]['version'] for part in home.PARTS}
        again = self.as_user('a@x', json.dumps(versions))
        for part in home.PARTS:
            self.assertEqual(again[part], {'unchanged': True, 'version': versions[part]})
        WAITING['a@x'].append({'docname': 'A-2'})
        self.addCleanup(WAITING['a@x'].pop)
        home.changed(['a@x'])
        later = self.as_user('a@x', versions)
        self.assertEqual([i['docname'] for i in later['inbox']['items']], ['A-1', 'A-2'])
        self.assertEqual(later['alerts'], {'unchanged': True, 'version': versions['alerts']})
        self.assertEqual(later['cockpit'], {'unchanged': True, 'version': versions['cockpit']})

    def test_versions_are_read_carefully(self):
        first = self.as_user('a@x')
        inbox = first['inbox']['version']
        for wrong in ('not json', '[1]', '"text"', {'inbox': 'old'}, {'inbox': [inbox]}, {'inbox': None},
                      '[' * 5000, json.dumps({'inbox': inbox, 'pad': 'x' * 3000})):
            self.assertNotIn('unchanged', json.dumps(self.as_user('a@x', wrong)['inbox']), str(wrong)[:20])
        self.assertEqual(home._seen(json.dumps({'inbox': inbox, 'other': 'x', 'alerts': 3})), {'inbox': inbox})
        self.assertEqual(home._seen('[' * 1000), {}, 'too deep to read: none')

    def test_a_change_drops_the_own_parts_of_those_it_concerns(self):
        self.as_user('a@x'), self.as_user('b@x')
        WAITING['a@x'].append({'docname': 'A-2'})
        self.addCleanup(WAITING['a@x'].pop)
        home.changed(['a@x'])
        self.assertEqual(len(self.as_user('a@x')['inbox']['items']), 2)
        self.assertEqual(len(self.site.after), 1, 'dropped again after the commit')

    def test_counts_live_ten_seconds_and_no_change_drops_everyone_s(self):
        self.as_user('a@x')
        self.assertEqual(self.site.cache.ttl['app_home:v1:cockpit:a@x'], home.COCKPIT_TTL)
        self.assertEqual(home.COCKPIT_TTL, 10)
        home.changed(['a@x'])
        self.as_user('a@x')
        self.assertEqual(len(self.site.counts), 1, 'the counts are not dropped by a change')
        self.site.cache.expire('app_home:v1:cockpit:')   # ten seconds later
        self.as_user('a@x')
        self.assertEqual(len(self.site.counts), 2)
        self.assertNotIn('Field Attendance Entry', phone_hooks.doc_events, 'no check-in drops every home')

    def test_an_answer_computed_across_a_change_is_not_kept(self):
        fake.session.user = 'a@x'
        real = home._own

        def own_while_a_change_commits(user):
            out = real(user)
            home.changed(['a@x'])
            return out
        with mock.patch.object(home, '_own', side_effect=own_while_a_change_commits):
            self.as_user('a@x')
        self.assertFalse(any(k.startswith('app_home:v1:own:') for k in self.site.cache.values))
        self.as_user('a@x')
        self.assertTrue(any(k.startswith('app_home:v1:own:') for k in self.site.cache.values))

    def test_card_failures_are_logged_once_an_hour_and_refusals_never(self):
        self.site.failing = fake.PermissionError('no')
        self.assertIsNone(self.as_user('a@x')['cockpit']['cards'][0]['value'])
        self.assertEqual(self.site.logged, [])
        self.site.failing = KeyError('broken')
        for _ in range(3):
            self.site.cache.expire('app_home:v1:cockpit:')
            self.assertIsNone(self.as_user('a@x')['cockpit']['cards'][0]['value'])
        self.assertEqual(self.site.logged, ['App home: card not counted: Waiting'])

    def test_the_feeding_changes_are_hooked(self):
        self.assertEqual(phone_hooks.doc_events, {'Notification Log': {'after_insert': home.__name__ + '.on_bell'}})
        self.assertEqual(phone_hooks.scheduler_events['cron']['* * * * *'], [home.__name__ + '.sweep'])
        with mock.patch.object(home, 'changed') as changed:
            home.on_bell({'for_user': 'b@x'})
        changed.assert_called_once_with(['b@x'])

    def test_notices_marked_read_drop_the_home(self):
        source = (ROOT / 'erpnext_drive_integrations/team_tasks/inbox.py').read_text(encoding='utf-8')
        self.assertIn("home.changed([me['user']])", source.split('def _read')[1])

    def test_the_notification_service_drops_the_homes_of_the_people_it_writes_for(self):
        # P299's `_close` also reads each record's channel (for_update): None here.
        fake.db.get_value = lambda doctype, name, field, **_: {('ToDo', 'T-1', 'owner'): 'req@x'}.get((doctype, name, field))
        fake.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: False)
        with mock.patch.object(home, 'changed') as changed, mock.patch.object(service, '_sender', return_value=None):
            service._close([types.SimpleNamespace(name='R1', user='a@x', channel=None, waiting_since=None),
                            types.SimpleNamespace(name='R2', user='b@x', channel=None, waiting_since=None)],
                           'ToDo', 'T-1')
            fake.get_all = lambda *a, **k: []
            service.forget('b@x')
        self.assertEqual(changed.call_args_list, [mock.call(['a@x', 'b@x', 'req@x']), mock.call(['b@x'])])

    def test_leave_entered_by_hr_tickles_the_employee_s_phone_too(self):
        values = {('Leave Application', 'L-1', 'owner'): 'hr@x', ('Leave Application', 'L-1', 'employee'): 'EMP-1',
                  ('Employee', 'EMP-1', 'user_id'): 'worker@x'}
        fake.db.get_value = lambda doctype, name, field, **_: values.get((doctype, name, field))
        fake.get_meta = lambda doctype: types.SimpleNamespace(has_field=lambda field: doctype == 'Leave Application')
        with mock.patch.object(service, '_sender', return_value=object()):
            service._close([types.SimpleNamespace(name='R1', user='a@x', channel=None, waiting_since=None)],
                           'Leave Application', 'L-1')
        self.assertEqual(self.site.jobs[-1][1]['users'], ['a@x', 'hr@x', 'worker@x'])
        values[('Employee', 'EMP-1', 'user_id')] = 'hr@x'
        with mock.patch.object(service, '_sender', return_value=object()):
            home.changed(home.requesters('Leave Application', 'L-1'))
        self.assertEqual(self.site.jobs[-1][1]['users'], ['hr@x'], 'the maker who is the employee: once')

    def test_a_gone_document_type_gives_nobody_and_never_stops_the_service(self):
        fake.db.exists = lambda doctype, name=None: name != 'Old Type'
        fake.db.get_value = lambda *_, **__: None  # the record's channel (P299)
        fake.get_meta = lambda doctype: (_ for _ in ()).throw(AssertionError('never asked'))
        self.assertEqual(home.requesters('Old Type', 'X-1'), [])
        with mock.patch.object(home, 'changed', side_effect=RuntimeError('cache down')), \
                mock.patch.object(service, '_sender', return_value=None):
            self.assertEqual(service._close([types.SimpleNamespace(name='R1', user='a@x', channel=None,
                                                                   waiting_since=None)], 'Old Type', 'X-1'), 1)
        self.assertEqual(self.site.logged, ['App home not refreshed'])

    def test_notify_drops_the_homes_only_of_records_it_made_that_wait(self):
        fake.db.exists = lambda *_, **__: False
        fake.get_doc = lambda d: types.SimpleNamespace(insert=lambda **_: types.SimpleNamespace(name='R-' + d['user']))
        with mock.patch.object(home, 'changed') as changed, mock.patch.object(service, '_queue', return_value='short'):
            service.notify(['b@x', 'c@x'], 'decide', 'ToDo', 'T-1', reason='approval', state='Open')
            changed.assert_called_once_with(['b@x', 'c@x'])
            changed.reset_mock()
            service.notify(['b@x'], 'inform', 'ToDo', 'T-1', text='Done.')
            changed.assert_not_called()
            fake.db.exists = lambda *_, **__: True  # already told: nothing made
            service.notify(['b@x'], 'decide', 'ToDo', 'T-1', reason='approval', state='Open')
            changed.assert_not_called()


class Tickle(unittest.TestCase):
    def setUp(self):
        self.site = Site()
        self.site.install()
        self.sent = []
        patch = mock.patch('erpnext_drive_integrations.mobile_push.sender.deliver',
                           side_effect=lambda users, kind: self.sent.append((users, kind)))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_change_queues_the_message_after_the_commit(self):
        with mock.patch.object(service, '_sender', return_value=object()):
            home.changed(['a@x', 'b@x', 'a@x'])
        self.assertEqual(self.site.jobs, [(home.__name__ + '.tickle',
                                           {'queue': 'short', 'enqueue_after_commit': True,
                                            'users': ['a@x', 'b@x']})])
        with mock.patch.object(service, '_sender', return_value=None):
            home.changed(['a@x'])
        self.assertEqual(len(self.site.jobs), 1, 'no phone channel: nothing queued')

    def test_the_message_carries_only_its_kind_and_goes_once_in_its_window(self):
        home.tickle(['a@x', 'Administrator'])
        home.tickle(['a@x', 'b@x'])
        self.assertEqual(self.sent, [(['a@x'], 'home_changed'), (['b@x'], 'home_changed')])
        message = push_rules.message('token', home.KIND)['message']
        self.assertEqual(message['data'], {'v': '2', 'kind': 'home_changed'})
        # It shows nothing, so normal priority (Android lowers apps that wake phones for nothing); collapsed.
        self.assertEqual(message['android']['priority'], 'NORMAL')
        self.assertEqual(message['android']['collapse_key'], 'home_changed:')
        self.assertEqual(push_rules.priority('approval'), 'HIGH')

    def test_a_change_inside_the_window_still_reaches_the_phone(self):
        home.tickle(['a@x'])
        home.tickle(['a@x'])
        home.tickle(['a@x'])
        self.assertEqual(self.sent, [(['a@x'], 'home_changed')])
        self.assertEqual(self.site.cache.hashes[home.PENDING], {'a@x': 1}, 'remembered once')
        home.sweep()
        self.assertEqual(self.sent, [(['a@x'], 'home_changed')] * 2, 'one more after the window')
        home.sweep()
        self.assertEqual(len(self.sent), 2, 'nothing pending: nothing sent')


class Contract(unittest.TestCase):
    def test_the_call_is_in_the_contract(self):
        self.assertIn('phone_app/api.py:app_home', [what for what, _ in contract.parts()])
        self.assertEqual(contract.FINGERPRINT, contract.compute())

    def test_the_locked_phone_may_not_read_the_home(self):
        text = (ROOT / 'erpnext_drive_integrations/custom_hr/send_token.py').read_text(encoding='utf-8')
        self.assertNotIn("'phone_app.api.app_home'", text.split('CALLS = {')[1].split('}')[0],
                         'the app home needs the open app')
        self.assertIn("_P + 'notifications.api.waiting': None,", text)


if __name__ == '__main__':
    unittest.main()
