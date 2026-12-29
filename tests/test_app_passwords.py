"""App passwords are not for people (P360): `custom_hr/app_passwords.py` (the alerts, the list, the daily check) with a stand-in for the sign-in
service, and what can be asked of `integrations/authentik/app-passwords/app_passwords.py` without a database. The rule itself is a trigger in
PostgreSQL: `integrations/authentik/app-passwords/test_native.py` tries it on a real authentik ("Real authentik")."""
import contextlib
import datetime
import importlib.util
import json
import sys
import types
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from owner_site import fake, gates, ownership, signin_service
from erpnext_drive_integrations.custom_hr import app_passwords
from erpnext_drive_integrations.phone_app import signup_authentik

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('app_passwords_signin', ROOT / 'integrations/authentik/app-passwords/app_passwords.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
PROFILE = {'expect_base_url': 'https://sso.example.com', 'caller_group': 'ERP'}


class Inbox(types.SimpleNamespace):
    """admin_alerts/api.py as far as it is asked: one row for each key."""
    DOCTYPE = 'System Alert'
    enabled = staticmethod(lambda: True)

    @staticmethod
    def validate(alert):
        assert alert['title'] and len(alert['title']) <= 140 and len(alert['detail']) <= 2000 and alert['severity'] in ('critical', 'warning')
        return alert

    def upsert(self, source, alert):
        key = f"{source}:{alert['key']}"
        if alert['state'] == 'open' and self.rows.get(key, {}).get('state') != 'open':
            self.mails.append(key)
        if alert['state'] == 'open' or key in self.rows:
            self.rows[key] = dict(alert)


class Base(unittest.TestCase):
    def setUp(self):
        self.inbox, self.logs, self.kept, self.client = {}, [], {}, types.SimpleNamespace(call=self.api)
        self.conf = {'cloud_app_passwords': True}
        # The real time, because the reader of the log takes no date from the future as its place.
        self.start = gates.NOW[0] = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
        self.mails = []                       # one mail each time an alert opens
        api = Inbox(rows=self.inbox, mails=self.mails)
        import erpnext_drive_integrations.admin_alerts as package
        db = types.SimpleNamespace(get_global=self.kept.get, set_global=self.keep, commit=lambda: None, rollback=lambda: None)
        with contextlib.ExitStack() as patches:
            for patch in (mock.patch.object(package, 'api', api, create=True), mock.patch.dict(sys.modules, {'erpnext_drive_integrations.admin_alerts.api': api}),
                          mock.patch.object(fake, 'db', db), mock.patch.object(fake, 'conf', self.conf),
                          mock.patch.object(fake, 'log_error', side_effect=lambda **said: self.logs.append((said, repr(sys.exc_info()[1]))), create=True),
                          mock.patch.object(fake, 'get_all', side_effect=self.open_alerts, create=True),
                          mock.patch.object(signin_service, 'client', side_effect=lambda: self.client),
                          mock.patch.object(signin_service, 'config', return_value=('https://sso.example.com', 'x' * 20))):
                patches.enter_context(patch)
            self.addCleanup(patches.pop_all().close)

    def keep(self, key, value):
        assert len(value.encode()) < 60000, 'the place takes 65,535 bytes'
        self.kept[key] = value

    def open_alerts(self, doctype, filters, fields):
        start = filters['alert_key'][1].rstrip('%')
        return [{'alert_key': k, **{f: a[f] for f in ('title', 'detail', 'severity')}} for k, a in self.inbox.items() if a['state'] == 'open' and k.startswith(start)]

    def api(self, *_, **__):
        raise NotImplementedError


class Site(Base):
    """A sign-in service that lists, makes and deletes tokens and keeps a log, as authentik's API does. `rule`: short, refuse, or '' when it is gone."""

    def setUp(self):
        super().setUp()
        self.rule, self.noted, self.down, self.closed, self.after_list = 'short', True, False, (), None
        self.tokens, self.events, self.asked = {}, [], []

    def away_from_the_hour(self):
        """An alert is for one hour. Never behind the real clock, at which the reader of the log starts."""
        self.start = gates.NOW[0] = (self.start + datetime.timedelta(hours=1)).replace(minute=5)

    def later(self, **by):
        gates.NOW[0] += datetime.timedelta(**by)

    def at(self, minutes=0):
        return (self.start + datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M')

    def note(self, action, **more):
        self.events.append({'pk': f'e{len(self.events)}', 'action': action, 'created': ownership.now().isoformat(), 'user': {}, 'context': {}, **more})

    def make(self, name, intent='app_password', user=(7, 'ravi@x'), by='ravi@x', ends=5, noted=True):
        self.made = getattr(self, 'made', 0) + 1
        number = f'{self.made:032x}'
        end = (ownership.now() + datetime.timedelta(minutes=ends)).isoformat() if ends else None
        self.tokens[name] = {'identifier': name, 'pk': number, 'intent': intent, 'user': user[0], 'user_obj': {'username': user[1]}, 'expires': end, 'expiring': bool(ends)}
        if intent == 'app_password' and noted:
            self.note('custom_app_password', context={'token': number, 'account': user[0], 'account_name': user[1], 'ends': end})
        if by:
            self.note('model_created', user={'username': by}, context={'model': {'app': 'authentik_core', 'model_name': 'token', 'pk': number, 'name': name}})
        return self.tokens[name]

    def api(self, method, path, data=None, ok=(200,), extra=None):
        name, _, query = path.partition('?')
        self.asked.append((method, name))
        if self.down or any(name.startswith(c) for c in self.closed):
            raise signup_authentik.SigninServiceError('no answer')
        query = dict(urllib.parse.parse_qsl(query))
        if name == 'core/users/me/':
            return {'user': {'pk': 50}}
        if name == 'events/events/':
            rows = [e for e in reversed(self.events) if query.get('context_model_pk', '') == str((e['context'].get('model') or {}).get('pk', ''))
                    and ('action' not in query or query['action'] in e['action'])]
            return self.page(sorted(rows, key=lambda e: e['created'], reverse=True), query)
        if (method, name) == ('GET', 'core/tokens/'):
            rows = [t for t in self.tokens.values() if t['intent'] == query['intent'] and str(t['expiring']).lower() == query.get('expiring', str(t['expiring']).lower())]
            answer = self.page(sorted(rows, key=lambda t: t['expires'] or '~', reverse=True), query)
            if self.after_list and query.get('expiring') == 'true':
                self.after_list()
            return answer
        if method == 'POST':
            if self.rule in ('refuse', 'broken') and data['intent'] == 'app_password':
                raise signup_authentik.SigninServiceError('HTTP 500', 500)
            return self.make(data['identifier'], data['intent'], (50, 'erp'), 'erp', 5 if self.rule else 180, self.noted)
        one = urllib.parse.unquote(name.split('/')[2])
        return self.tokens[one] if method == 'GET' else self.tokens.pop(one, None) and None

    @staticmethod
    def page(rows, query):
        size, page = int(query.get('page_size', 20)), int(query.get('page', 1))
        return {'results': rows[(page - 1) * size:page * size], 'pagination': {'next': page + 1 if page * size < len(rows) else 0}}

    def one(self, account=7):
        """The open alert of this hour about an account."""
        return self.open()[f'app-password.{account}.{ownership.now():%y%m%d%H}']

    def open(self):
        return {k.partition(':')[2]: a for k, a in self.inbox.items() if a['state'] == 'open'}


class TheAlerts(Site):
    def setUp(self):
        super().setUp()
        self.away_from_the_hour()

    def test_a_new_one_is_a_serious_alert_with_who_and_when_and_without_its_name(self):
        app_passwords.tick()
        self.make('my secret note')
        self.later(seconds=30)
        self.assertEqual(app_passwords.tick(), {'code': 'done'})
        alert = self.one()
        self.assertEqual((alert['severity'], alert['title']), ('critical', 'App password made for ravi@x'))
        self.assertEqual(alert['detail'], f"By ravi@x, {self.at()}. Ends {self.at(5)}. Delete it if you don't know why.")
        self.assertNotIn('secret note', json.dumps(self.inbox) + json.dumps(self.kept))
        self.inbox.clear()
        app_passwords.tick()
        self.assertEqual(self.open(), {}, 'told once')

    def test_who_did_it_is_waited_for_a_minute_and_then_nobody_is_named(self):
        app_passwords.tick()
        self.make('x', by=None, ends=None)
        app_passwords.tick()
        self.assertEqual(self.open(), {})
        self.later(minutes=1)
        app_passwords.tick()
        self.assertEqual(self.one()['detail'], f"By someone unknown, {self.at()}. Ends never. Delete it if you don't know why.")

    def test_what_authentiks_own_shell_did_was_the_server(self):
        app_passwords.tick()
        self.make('x', by=app_passwords.SHELL)
        app_passwords.tick()
        self.assertTrue(self.one()['detail'].startswith('By the server, '))

    def test_two_thousand_of_one_person_are_one_alert_and_hide_nobody(self):
        app_passwords.tick()
        for number in range(2000):
            self.make(f'n{number}')
        self.make('hers', user=(8, 'ann@x'), by='ann@x')
        for _ in range(3):
            self.assertEqual(app_passwords.tick(), {'code': 'done'}, self.logs)
            self.later(seconds=30)
        self.assertEqual(sorted(a['title'] for a in self.open().values()), ['2000 app passwords made for ravi@x', 'App password made for ann@x'])
        self.assertEqual(len(self.mails), 2)
        self.make('one more')
        app_passwords.tick()
        self.assertEqual((self.one()['title'], len(self.mails)), ('2001 app passwords made for ravi@x', 2))
        self.assertIn(f'The last by ravi@x, {self.at(1)}.', self.one()['detail'])

    def test_minute_after_minute_each_is_counted_once_and_mailed_again_after_an_hour(self):
        app_passwords.tick()
        for minute in range(12):
            for number in range(170):
                self.make(f'{minute}-{number}')
            self.later(minutes=1)
            self.assertEqual(app_passwords.tick(), {'code': 'done'}, self.logs)
        self.assertEqual((self.one()['title'], len(self.mails)), ('2040 app passwords made for ravi@x', 1))
        self.later(hours=1)
        self.make('later')
        app_passwords.tick()
        self.assertEqual((self.one()['title'], len(self.mails)), ('App password made for ravi@x', 2))

    def test_many_accounts_are_ten_alerts_and_one_with_the_number_of_the_rest(self):
        app_passwords.tick()
        for number in range(1300):
            self.make(f'n{number}', user=(100 + number, f'u{number}'))
        self.assertEqual(app_passwords.tick(), {'code': 'done'}, self.logs)
        titles = [a['title'] for a in self.open().values()]
        self.assertEqual((len(titles), titles[-1]), (11, '1290 more app passwords made'))
        self.later(days=1, minutes=1)
        app_passwords.tick()
        self.assertEqual(self.open(), {}, 'over when they have ended')

    def test_the_alert_is_over_when_the_app_password_is_gone(self):
        app_passwords.tick()
        self.make('x', ends=None)
        app_passwords.tick()
        self.later(days=1)
        app_passwords.tick()
        self.assertEqual(len(self.open()), 1)
        del self.tokens['x']
        self.later(days=1, minutes=1)
        app_passwords.tick()
        self.assertEqual(self.open(), {})

    def test_the_alert_is_over_although_the_account_has_an_older_one(self):
        self.make('old', ends=None)
        app_passwords.tick()
        self.make('x')
        app_passwords.tick()
        self.assertIn('App password made for ravi@x', [a['title'] for a in self.open().values()])
        self.later(days=1, minutes=1)
        app_passwords.tick()
        self.assertEqual([a['title'] for a in self.open().values()], ['App passwords today: 1'])

    def test_a_failing_daily_check_or_list_holds_no_alert_back(self):
        for closed in ('core/users/me/', 'core/tokens/'):
            with self.subTest(closed):
                self.closed = ()
                app_passwords.tick()
                self.later(days=2)
                self.closed = (closed,)
                self.make('x ' + closed)
                self.assertEqual(app_passwords.tick(), {'code': 'not_read'})
                self.assertEqual(self.one()['title'], 'App password made for ravi@x')


class WithoutAnEntry(Site):
    def setUp(self):
        super().setUp()
        self.away_from_the_hour()

    def test_one_whose_entry_was_deleted_before_it_was_read_is_told(self):
        app_passwords.tick()
        self.make('x', noted=False)
        app_passwords.tick()
        self.assertEqual(self.one()['detail'], f"By ravi@x, {self.at()}. Ends {self.at(5)}. Delete it if you don't know why.")
        self.inbox.clear()
        app_passwords.tick()
        self.assertEqual(self.open(), {}, 'told once')

    def test_an_entry_deleted_after_it_was_read_is_told_and_over_after_a_day(self):
        app_passwords.tick()
        self.make('x')
        app_passwords.tick()
        self.events = [e for e in self.events if e['action'] != 'custom_app_password']
        self.later(minutes=1)
        app_passwords.tick()
        self.assertEqual(self.open()['app-passwords-deleted']['severity'], 'critical')
        self.later(days=2)
        app_passwords.tick()
        self.assertEqual(self.open(), {})

    def test_one_that_waits_for_who_did_it_is_told_although_its_entry_is_deleted(self):
        app_passwords.tick()
        self.make('x', by=None)
        app_passwords.tick()
        self.assertEqual(self.open(), {})
        self.events = [e for e in self.events if e['action'] != 'custom_app_password']
        self.later(seconds=30)
        for _ in range(2):
            app_passwords.tick()
            self.assertEqual(self.one()['title'], 'App password made for ravi@x', 'counted once')
            self.assertIn('app-passwords-deleted', self.open())

    def test_new_ones_do_not_put_the_alert_off(self):
        app_passwords.tick()
        for number in range(3):
            self.make(f'n{number}', by=None)
            app_passwords.tick()
            self.assertEqual(len(self.open()), number // 2, 'told at 80 seconds')
            self.later(seconds=40)
        app_passwords.tick()
        self.assertEqual(self.one()['title'], '3 app passwords made for ravi@x')

    def test_one_made_between_the_two_readings_is_told_once(self):
        app_passwords.tick()
        self.after_list = lambda: (setattr(self, 'after_list', None), self.make('x'))
        for _ in range(3):
            app_passwords.tick()
            self.later(minutes=1)
        self.assertEqual([a['title'] for a in self.open().values()], ['App password made for ravi@x'])

    def test_one_without_an_entry_is_seen_among_many_of_another_person(self):
        app_passwords.tick()
        for number in range(1500):
            self.make(f'n{number}')
        self.make('x', user=(8, 'ann@x'), by='ann@x', noted=False)
        app_passwords.tick()
        self.assertEqual(self.one(8)['title'], 'App password made for ann@x')

    def test_too_many_to_tell_a_new_one_is_told_after_an_hour(self):
        for number in range(1200):
            self.make(f'n{number}', user=(100 + number, f'u{number}'), ends=None)
        app_passwords.tick()
        self.later(minutes=61)
        app_passwords.tick()
        self.assertIn('app-passwords-silent', self.open())


class TheListAndTheCheck(Site):
    def test_what_was_there_is_listed_once_and_nothing_is_removed(self):
        self.make('old', ends=None)
        self.later(days=3)
        app_passwords.tick()
        alert = self.open()['app-passwords-today']
        self.assertEqual((alert['title'], alert['detail'], alert['severity']), ('App passwords today: 1', 'ravi@x, ends never', 'warning'))
        self.assertEqual(set(self.tokens), {'old'})
        self.inbox.clear()
        self.later(days=1, minutes=1)
        app_passwords.tick()
        self.assertEqual(self.open(), {}, 'listed once')

    def test_a_long_list_says_how_many_are_left_out_and_is_over_when_they_are_gone_or_after_a_week(self):
        for gone in (True, False):
            with self.subTest(gone):
                self.kept.clear()
                self.inbox.clear()
                self.tokens.clear()
                for number in range(300):
                    self.make(f'n{number}', user=(100 + number, f'person{number}@x'), ends=None)
                app_passwords.tick()
                alert = self.open()['app-passwords-today']
                lines = alert['detail'].split('\n')
                self.assertEqual((alert['title'], lines[-1]), ('App passwords today: 300', f'and {301 - len(lines)} more'))
                self.assertTrue(all(line.endswith(', ends never') for line in lines[:-1]))
                if gone:
                    self.tokens.clear()
                self.later(days=1 if gone else 6, minutes=1)
                app_passwords.tick()
                self.assertEqual('app-passwords-today' in self.open(), not gone)
                self.later(days=1, minutes=1)
                app_passwords.tick()
                self.assertNotIn('app-passwords-today', self.open())

    def test_our_own_check_raises_no_alert_and_leaves_nothing(self):
        for _ in range(3):
            app_passwords.tick()
            app_passwords.tick()
            self.later(days=1, minutes=1)
        self.assertEqual((self.open(), self.tokens, self.logs), ({}, {}, []))
        self.assertEqual(self.asked.count(('POST', 'core/tokens/')), 3, 'once a day')

    def test_a_refusal_is_as_good_as_a_short_end(self):
        self.rule = self.conf['cloud_app_passwords'] = 'refuse'
        self.assertEqual(app_passwords.tick(), {'code': 'done'})
        self.assertEqual((self.open(), self.tokens), ({}, {}))

    def test_the_rule_must_be_the_one_the_site_config_names(self):
        for named, rule in ((True, 'broken'), ('short', 'refuse'), ('refuse', 'short'), ('refuse', '')):
            with self.subTest((named, rule)):
                self.kept.clear()
                self.inbox.clear()
                self.conf['cloud_app_passwords'], self.rule = named, rule
                app_passwords.tick()
                self.assertEqual(self.open()['app-passwords-rule']['severity'], 'critical')
                self.assertEqual(self.tokens, {})

    def test_a_service_that_makes_no_token_at_all_is_no_broken_rule(self):
        api = self.client.call
        def none(method, *a, **k):
            if method == 'POST':
                raise signup_authentik.SigninServiceError('HTTP 500', 500)
            return api(method, *a, **k)
        self.client = types.SimpleNamespace(call=none)
        self.assertEqual(app_passwords.tick(), {'code': 'not_read'})
        self.assertEqual(self.open(), {})

    def test_the_rule_gone_is_a_serious_alert_and_over_when_it_is_back(self):
        for gone in ('rule', 'note'):
            with self.subTest(gone):
                self.rule, self.noted = '' if gone == 'rule' else 'short', gone != 'note'
                app_passwords.tick()
                self.assertEqual(self.open()['app-passwords-rule']['severity'], 'critical')
                self.assertEqual(self.tokens, {})
                self.rule, self.noted = 'short', True
                self.later(hours=1, minutes=1)
                app_passwords.tick()
                self.assertEqual(self.open(), {})
                self.later(days=1, minutes=1)

    def test_one_that_stayed_behind_is_deleted_at_the_next_check(self):
        self.make(app_passwords.CHECK + 'left', user=(50, 'erp'), noted=False)
        self.make(app_passwords.CHECK + 'not-ours', noted=False)
        app_passwords.tick()
        self.assertEqual(set(self.tokens), {app_passwords.CHECK + 'not-ours'})

    def test_no_answer_is_told_after_an_hour_and_the_check_is_not_tried_every_minute(self):
        self.down = True
        self.assertEqual(app_passwords.tick(), {'code': 'not_read'})
        self.assertEqual(self.open(), {})
        self.later(minutes=59)
        app_passwords.tick()
        self.assertEqual(self.open(), {})
        self.later(minutes=2)
        app_passwords.tick()
        self.assertEqual(self.open()['app-passwords-silent']['severity'], 'critical')
        self.assertEqual(self.asked.count(('GET', 'core/users/me/')), 2)
        self.down = False
        self.later(hours=1, minutes=1)
        app_passwords.tick()
        self.assertEqual({k for k in self.open()}, set())

    def test_off_until_the_site_config_says_so(self):
        for value in ({}, {'cloud_app_passwords': 'no'}, {'cloud_app_passwords': 1}, {'cloud_app_passwords': []}):
            with mock.patch.object(fake, 'conf', value):
                self.assertEqual(app_passwords.tick(), {'code': 'off'})
        self.assertEqual(self.asked, [])


class TheTool(unittest.TestCase):
    def test_the_profile_is_read_strictly(self):
        self.assertEqual([tool.checked(PROFILE)[k] for k in ('mode', 'minutes', 'listed')], ['short', 5, []])
        for wrong in ({'minutes': 0}, {'minutes': 61}, {'minutes': True}, {'minutes': '5'}, {'mode': 'off'}, {'listed': 'a'}, {'listed': ['a', 'a']}, {'listed': ['']},
                      {'expect_base_url': 'http://x'}, {'caller_group': ''}, {'minuts': 5}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                tool.checked({**PROFILE, **wrong})

    def test_only_numbers_and_known_words_go_into_the_database_text(self):
        text = tool.body('short', 5, [9, 3])
        self.assertIn('ARRAY[3, 9]::bigint[]', text)
        self.assertIn("interval '5 minutes'", text)
        self.assertNotIn('%(', text)
        with self.assertRaises(ValueError):
            tool.body('short', 5, ['1]; --'])

    def test_nothing_on_the_trigger_ties_a_column(self):
        source = Path(tool.__file__).read_text(encoding='utf-8')
        self.assertIn('BEFORE INSERT OR UPDATE ON', source)
        self.assertNotIn('UPDATE OF', source)

    def test_both_halves_name_the_same_entry_and_agree_on_the_limits(self):
        self.assertEqual(app_passwords.ACTION, tool.ACTION)
        self.assertLess(datetime.timedelta(minutes=tool.MINUTES[1]), app_passwords.LONGEST)
        self.assertLess(app_passwords.LONGEST, app_passwords.ASKED)


if __name__ == '__main__':
    unittest.main()
