"""P396: a person whose role, place in a site's team or account changed is told once, and the app can see the change by
one number. The real `mobile_push/events.py`, `sender.py`, `rules.py` and `custom_hr/access_number.py` on a small fake
site; Google is faked. These fail if the alert names anything, goes to anyone else or twice, if a phone of an account
that was switched off could still get another alert, if a change of access leaves the number as it was, or if the number
goes to anyone but the signed-in person whose app asked for it."""
import json
import sys
import types
import unittest
from unittest import mock

fake = types.ModuleType('frappe')
fake.conf, fake._ = {}, lambda s: s
fake.whitelist = lambda *a, **k: (lambda f: f)
fake.session = types.SimpleNamespace(user='admin@example.com')
for error in ('AuthenticationError', 'PermissionError', 'ValidationError', 'DoesNotExistError', 'TimestampMismatchError',
              'DuplicateEntryError', 'UniqueValidationError'):
    setattr(fake, error, type(error, (Exception,), {}))
utils = types.ModuleType('frappe.utils')
utils.cint = lambda v: int(v or 0)
utils.now_datetime = lambda: None
utils.nowdate = lambda: '2026-12-25'
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils})

from erpnext_drive_integrations.custom_hr import access_number, send_token, teams  # noqa: E402
from erpnext_drive_integrations.mobile_push import events, rules, sender  # noqa: E402

TOKEN = 'f' * 30 + ':APA91b' + 'x' * 120
ALERT = sender.JOB + 'deliver'
LAST = sender.JOB + 'last_alert'


class Row(dict):
    __getattr__ = dict.get


class Doc(Row):
    """A document in `on_update`: its values now, and as stored before the save."""

    def get_doc_before_save(self):
        return self['before']


def user(name, roles, enabled=1):
    return Row(name=name, enabled=enabled, roles=[Row(role=r) for r in roles])


def site(*members, enabled=1):
    return Row(name='SITE-1', enabled=enabled, members=[Row(m, enabled=m.get('enabled', 1)) for m in members])


def member(person, role='Staff', **more):
    return dict(user=person, team_role=role, **more)


class Told(unittest.TestCase):
    """Point 1: who is told, once, and what goes to Google."""

    def setUp(self):
        self.jobs, self.phones, self.deleted, self.lines, self.waiting = [], {}, [], [], []
        fake.conf = {'mobile_push_fcm_key_file': '/run/secrets/fcm.json'}
        fake.flags = Row()
        fake.session.user = 'admin@example.com'
        fake.enqueue = lambda method, **job: self.jobs.append((method, job))
        fake.get_all = self.get_all
        fake.delete_doc = lambda doctype, name, **k: (self.deleted.append((name, k.get('delete_permanently'))), self.phones.pop(name))
        fake.db = types.SimpleNamespace(set_value=lambda d, name, field, value: self.phones[name].update({field: value}),
                                        after_commit=types.SimpleNamespace(add=self.waiting.append))
        fake.cache = types.SimpleNamespace(get_value=lambda key: ['access', 10 ** 12] if key == sender.CACHE_KEY else None,
                                           set_value=lambda *a, **k: None)
        fake.logger = lambda name=None: types.SimpleNamespace(info=self.lines.append, error=self.lines.append)
        fake.log_error = lambda *a, **k: self.lines.append(str(a))

    def get_all(self, doctype, filters=None, fields=None, pluck=None):
        def fits(row):
            return all(row.get(k) in v[1] if isinstance(v, list) else row.get(k) == v for k, v in filters.items())
        return [name if pluck else Row(row, name=name) for name, row in self.phones.items() if fits(row)]

    def save_user(self, now, before):
        events.on_user_update(Doc(now, before=before))

    def save_site(self, now, before):
        events.on_site_update(Doc(now, before=before))

    def commit(self):
        """What waits for the commit runs, as Frappe runs it."""
        while self.waiting:
            self.waiting.pop(0)()
        return self.jobs

    def told(self):
        self.commit()
        return [u for method, job in self.jobs for u in job.get('users', ()) if method == ALERT]

    def test_a_role_given_or_taken_tells_that_person_once(self):
        self.save_user(user('a@example.com', ['Employee', 'HR User']), user('a@example.com', ['Employee']))
        self.save_user(user('a@example.com', ['Employee']), user('a@example.com', ['Employee', 'HR User']))
        self.assertEqual(self.told(), ['a@example.com'], 'two saves of one request: one alert')
        self.assertEqual(self.jobs, [(ALERT, dict(queue='short', users=['a@example.com'], kind='access_changed'))])
        fake.flags = Row()  # the next request
        self.save_user(user('a@example.com', ['Employee']), user('a@example.com', ['Employee', 'HR User']))
        self.assertEqual(self.told(), ['a@example.com'] * 2)

    def test_a_save_that_changes_no_role_tells_nobody_and_a_new_account_neither(self):
        same = user('a@example.com', ['Employee'])
        self.save_user(same, same)
        self.save_user(Row(same, custom_chat_name='a.person'), same)  # the chat name: the number finds it (P392)
        self.save_user(user('b@example.com', ['Employee']), None)
        self.assertEqual(self.commit(), [])

    def test_the_persons_own_change_reaches_their_own_phone_and_no_system_user(self):
        fake.session.user = 'a@example.com'
        self.save_user(user('a@example.com', ['HR User']), user('a@example.com', []))
        self.save_user(user('Administrator', ['HR User']), user('Administrator', []))
        self.assertEqual(self.told(), ['a@example.com'])

    def test_a_place_in_a_team(self):
        before = site(member('stays@example.com'), member('leaves@example.com'), member('moves@example.com', 'Supervisor'),
                      member('off@example.com', 'Approver'))
        now = site(member('stays@example.com'), member('moves@example.com', 'Approver'), member('new@example.com', 'Verifier'),
                   member('off@example.com', 'Approver', enabled=0))
        self.save_site(now, before)
        self.assertEqual(self.told(), ['leaves@example.com', 'moves@example.com', 'new@example.com', 'off@example.com'])

    def test_an_engineer_is_told_when_a_supervisor_is_given_to_them_and_a_department_counts(self):
        plain, engineer = member('sup@example.com', 'Supervisor'), member('eng@example.com', 'Verifier')
        self.save_site(site(dict(plain, verifier='eng@example.com'), engineer), site(plain, engineer))
        self.assertEqual(self.told(), ['eng@example.com'])
        fake.flags, self.jobs = Row(), []
        self.save_site(site(dict(plain, department='D-2')), site(dict(plain, department='D-1')))
        self.assertEqual(self.told(), ['sup@example.com'])

    def test_a_site_switched_off_tells_its_team_and_any_other_change_of_the_site_nobody(self):
        team = [member('a@example.com'), member('b@example.com', 'Approver')]
        self.save_site(dict(site(*team), radius_m=200), site(*team))
        self.assertEqual(self.commit(), [])
        self.save_site(site(*team, enabled=0), site(*team))
        self.assertEqual(self.told(), ['a@example.com', 'b@example.com'])

    def test_a_new_site_tells_its_team(self):
        self.save_site(site(member('a@example.com')), None)
        self.assertEqual(self.told(), ['a@example.com'])

    def test_nothing_while_the_site_is_migrated_or_without_the_phone_channel(self):
        for flags, conf in ((Row(in_migrate=True), fake.conf), (Row(in_install=True), fake.conf), (Row(in_patch=True), fake.conf), (Row(), {})):
            fake.flags, fake.conf = flags, conf
            self.save_user(user('a@example.com', ['HR User']), user('a@example.com', []))
        self.assertEqual(self.commit(), [])

    def sent(self, method, **job):
        post = mock.Mock(return_value=types.SimpleNamespace(status_code=200, json=lambda: {}, headers={}))
        with mock.patch.object(sender, '_key', return_value={'project_id': 'demo'}), mock.patch.object(sender.requests, 'post', post):
            getattr(sender, method)(**job)
        return [call.kwargs['json']['message'] for call in post.call_args_list]

    def test_the_message_names_no_role_no_site_and_nobody(self):
        self.phones['MD-1'] = dict(user='a@example.com', enabled=1, token=TOKEN)
        self.phones['MD-2'] = dict(user='b@example.com', enabled=1, token='other')
        fake.utils.now_datetime = lambda: None
        self.save_site(site(member('a@example.com', 'Approver', department='D-1')), site())
        job = {k: v for k, v in self.commit()[0][1].items() if k != 'queue'}
        message, = self.sent('deliver', **job)
        self.assertEqual(message['token'], TOKEN, 'only that person\'s phone')
        self.assertRegex(message['data'].pop('alert_id'), r'^[0-9a-f]{24}$')
        self.assertEqual(message['data'], {'v': '2', 'kind': 'access_changed'}, 'nothing but its kind')
        self.assertEqual(message['android'], {'priority': 'HIGH', 'ttl': '3600s', 'collapse_key': 'access_changed:'})
        self.assertNotIn('notification', message, 'the phone writes the sentence')

    def test_an_account_switched_off_gets_one_last_alert_and_its_phone_is_off_at_once(self):
        self.phones['MD-1'] = dict(user='a@example.com', enabled=1, token=TOKEN)
        self.save_user(user('a@example.com', ['HR User'], enabled=0), user('a@example.com', ['HR User']))
        self.assertEqual(self.phones['MD-1']['enabled'], 0, 'no other alert reaches it from here on')
        self.assertEqual(self.jobs, [], 'nothing before the commit')
        self.assertEqual(self.commit(), [(LAST, dict(queue='short', user='a@example.com', kind='access_changed'))])
        self.assertEqual(self.sent('deliver', users=['a@example.com'], kind='approval'), [], 'an approval of the same moment')
        message, = self.sent('last_alert', user='a@example.com', kind='access_changed')
        self.assertEqual((message['token'], message['data']['kind']), (TOKEN, 'access_changed'))
        self.assertEqual((self.phones, self.deleted), ({}, [('MD-1', True)]), 'deleted for good')
        self.assertNotIn(TOKEN, str(self.lines) + str(self.jobs), 'the address is in no job and no log')

    def test_the_last_alert_deletes_the_phone_also_when_google_cannot_be_reached(self):
        self.phones['MD-1'] = dict(user='a@example.com', enabled=0, token=TOKEN)
        self.phones['MD-2'] = dict(user='a@example.com', enabled=1, token='signed in again meanwhile')
        with mock.patch.object(sender, '_key', side_effect=FileNotFoundError('gone')):
            sender.last_alert('a@example.com', 'access_changed')
        self.assertEqual(list(self.phones), ['MD-2'])

    def test_an_account_that_was_off_already_or_a_site_without_the_channel_deletes_at_once(self):
        for before, conf in ((user('a@example.com', [], enabled=0), fake.conf), (user('a@example.com', []), {}), (None, fake.conf)):
            self.phones['MD-1'], fake.conf = dict(user='a@example.com', enabled=1, token=TOKEN), conf
            self.save_user(user('a@example.com', [], enabled=0), before)
            self.assertEqual((self.phones, self.commit()), ({}, []))

    def test_a_queue_that_is_down_stops_no_save_and_is_logged_without_a_name(self):
        fake.enqueue = mock.Mock(side_effect=ConnectionError('redis for a@example.com is gone'))
        self.phones['MD-1'] = dict(user='b@example.com', enabled=1, token=TOKEN)
        self.save_user(user('a@example.com', ['HR User']), user('a@example.com', []))
        self.save_site(site(member('c@example.com')), site())
        self.save_user(user('b@example.com', [], enabled=0), user('b@example.com', []))
        self.commit()  # raises nothing, so what waits for the commit after it runs too, and the answer is the save's
        self.assertEqual(fake.enqueue.call_count, 3)
        self.assertEqual(self.lines, ['access alert not queued (deliver): ConnectionError'] * 2 + [
            'access alert not queued (last_alert): ConnectionError'])
        self.assertEqual(self.phones['MD-1']['enabled'], 0, 'off all the same; the daily clean-up deletes it')

    def test_the_hooks_follow_every_save_of_a_user_and_a_site(self):
        from erpnext_drive_integrations.mobile_push import hooks
        base = 'erpnext_drive_integrations.mobile_push.events.'
        self.assertEqual(hooks.doc_events, {'User': {'on_update': base + 'on_user_update'}, 'Field Site': {'on_update': base + 'on_site_update'}})
        self.assertNotIn(rules.ACCESS_CHANGED, rules.QUIET_KINDS, 'it shows something')


class Number(unittest.TestCase):
    """Point 3: one number for "my access", with an answer the app reads anyway."""

    def setUp(self):
        self.roles, self.places, self.checks, self.leads = {'Employee'}, [('SITE-1', 'Staff', '')], [], set()
        self.employee, self.assigned, self.asked, self.logged, self.header = 'EMP-1', None, [], [], '1'
        self.chat = ()  # the site has no chat; else the person's chat name in a tuple
        fake.get_roles = lambda who=None: list(self.roles)

        def sql(query, values):
            self.asked.append(values)
            return self.checks if 'm.verifier=%s' in query else self.places
        fake.db = types.SimpleNamespace(sql=sql, exists=lambda *a: self.assigned,
                                        get_value=lambda doctype, *a, **k: self.employee if doctype == 'Employee' else self.chat[0],
                                        has_column=lambda doctype, field: bool(self.chat))
        fake.log_error = lambda title=None, message=None: self.logged.append(title)
        fake.logger = lambda name=None: types.SimpleNamespace(error=lambda *a, **k: self.logged.append(a[0]))
        fake.get_request_header = lambda name: self.header if name == 'X-Unformat-Access' else None
        fake.session.user = 'a@example.com'
        patch = mock.patch.object(teams, 'led_sites', lambda who: self.leads)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_same_access_gives_the_same_number_in_any_order(self):
        self.roles, self.places = {'Employee', 'HR User'}, [('SITE-1', 'Staff', ''), ('SITE-2', 'HR Exec', '')]
        first = access_number.number('a@example.com')
        self.places.reverse()
        self.assertEqual(access_number.number('a@example.com'), first)
        self.assertTrue(isinstance(first, int) and 0 <= first < 2 ** 48)
        self.assertEqual({v for values in self.asked for v in values}, {'a@example.com'}, 'only the person\'s own rows')

    def test_every_change_of_access_gives_another(self):
        seen = {access_number.number('a@example.com')}
        for change in (dict(roles={'Employee', 'HR User'}), dict(places=[('SITE-1', 'Supervisor', '')]),
                       dict(places=[('SITE-1', 'Supervisor', 'D-1')]), dict(checks=[('SITE-1',)]), dict(leads={'SITE-1'}),
                       dict(assigned='FWA-1'), dict(employee=None), dict(places=[])):
            for name, value in change.items():
                setattr(self, name, value)
            seen.add(access_number.number('a@example.com'))
        self.assertEqual(len(seen), 9)

    def test_a_chat_name_given_changed_or_taken_away_gives_another(self):
        numbers = []
        for self.chat in ((), (None,), ('a.person',), ('a.person2',), ('',)):
            numbers.append(access_number.number('a@example.com'))
        self.assertEqual(len(set(numbers[:4])), 4, 'no chat here, none yet, given, changed')
        self.assertEqual(numbers[4], numbers[1], 'taken away is the same as none')
        self.assertEqual(self.logged, [])

    def answered(self):
        response = types.SimpleNamespace(headers={})
        access_number.after_request(response=response, request=None)
        return response.headers

    def test_the_header_answers_only_the_signed_in_app_that_asked(self):
        self.assertEqual(self.answered(), {'X-Unformat-Access': str(access_number.number('a@example.com'))})
        self.header = None
        self.assertEqual(self.answered(), {}, 'not asked')
        self.header, fake.session.user = '1', 'Guest'
        self.assertEqual(self.answered(), {}, 'nobody signed in')
        fake.session.user = 'a@example.com'
        with mock.patch.object(send_token, 'in_use', lambda: True):
            self.assertEqual(self.answered(), {}, 'the send-only token of a locked phone')

    def test_a_number_that_cannot_be_read_stops_neither_the_answer_nor_the_start(self):
        fake.db.sql = mock.Mock(side_effect=RuntimeError('gone'))
        self.assertEqual(self.answered(), {})
        self.assertIsNone(access_number.for_start('a@example.com'))
        self.assertEqual(self.logged, ['access number not sent', 'Access number not read'])

    def test_the_start_answer_and_the_hook_carry_it(self):
        from pathlib import Path
        here = Path(access_number.__file__).parent
        self.assertIn("'access_number': access_number.for_start(user)", (here / 'app_start.py').read_text(encoding='utf-8'))
        self.assertIn('erpnext_drive_integrations.custom_hr.access_number.after_request', (here / 'hooks.py').read_text(encoding='utf-8'))
        self.assertNotIn('a@example.com', json.dumps(access_number.number('a@example.com')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
