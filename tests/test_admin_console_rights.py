"""Who gets an answer from which call of the admin console and of the page that starts a change: every call, every kind of
person and sign-in, with the real code on the fake sites of the other tests.

These checks fail if a call answers somebody the table does not name; if a new call of the console is not in the table; if one
may be called by a Guest or with a POST, or reads past the caller's rights; if any of them writes; if the two calls more people
may use answer a name or a value; or if /admin-computer sends a POST without the token against forged requests.
"""
import copy
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_console_history as history  # noqa: E402  (its fake site; imported as a module so its tests run once, there)
import test_admin_console_home as home  # noqa: E402

console, changes, fake = history.console, history.console.changes, history.fake
api, settings, past = console.api, console.console_settings, history.console_history
ADMIN, PERSON = history.ADMIN, history.PERSON
APP = home.APP
BOARD = [APP / f'admin_board/{name}.py' for name in ('console', 'jobs', 'console_settings', 'console_history', 'setting_facts')]


class TheCalls(unittest.TestCase):
    def test_each_is_a_get_for_people_signed_in_that_reads_with_no_way_round_the_rights(self):
        code = '\n'.join(p.read_text(encoding='utf-8') for p in BOARD)
        self.assertEqual(re.findall(r'@frappe\.whitelist\((.*)\)\n(?:@.*\n)*def (\w+)', code),
                         [("methods=['GET']", name) for name in ('needs_you', 'job_map', 'settings', 'impact', 'history')])
        for word in ('allow_guest', 'ignore_permissions', 'set_user', '.insert(', '.save(', '.submit(', 'set_value', 'db.set',
                     'db.sql', '.commit(', 'enqueue(', 'sendmail', '.delete(', 'delete_doc'):
            self.assertNotIn(word, code, word)

    def test_every_post_of_the_change_page_has_the_token(self):
        page = (APP / 'public/custom_hr/admin-computer.js').read_text(encoding='utf-8')
        self.assertEqual(page.count('fetch('), 1)
        post = re.search(r'if \(post\) \{(.*?)\n    \}', page, re.S).group(1)
        self.assertIn("options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;", post)
        self.assertEqual(re.findall(r"call\('(\w+)'[^;\n]*, true\)", page), ['change_start', 'change_cancel'])
        self.assertEqual(page.count("'POST'"), 1)


class TheValues(history.History):
    """Settings, impact, history, the lists of /admin-computer and the start of a change: one and the same door."""
    CALLS = {'settings': (settings.settings,), 'impact': (settings.impact, 'app', 'remind_hours', '5'),
             'history': (past.history,), 'people': (api.computer_list, 'people'), 'settings list': (api.computer_list, 'settings'),
             'start': (api.computer_change_start, 'app', 'remind_hours', '5', 'asked by the site')}

    def people(self):
        """(who, what is refused): None is let in."""
        self.users['Administrator'] = console.jobs.UserDoc('Administrator', ['System Manager'])
        self.users['hr@example.com'] = console.jobs.UserDoc('hr@example.com', ['HR Manager', 'HR User'])
        self.users['none@example.com'] = console.jobs.UserDoc('none@example.com', [])
        fake.local.headers = {}
        self.back_to('Guest', sid='Guest')
        yield 'Guest', 'refused'
        for user in ('none@example.com', PERSON, 'hr@example.com', 'Administrator'):
            self.computer(user)
            yield user, 'not_allowed'
        self.back_to(ADMIN, sid='a-password-session')
        yield 'admin, password', 'computer_only'
        self.phone()
        yield 'admin, app token', 'computer_only'
        del fake.local.cloud_native_binding
        self.back_to(ADMIN)
        fake.local.headers = {'Authorization': 'token a:b'}
        yield 'admin, API key', 'computer_only'
        for device in ('phone', 'tablet', 'apple', None):
            self.computer(ADMIN, device, sid=f'c-{device}')
            yield f'admin, sign-in marked {device}', 'computer_only'
        self.computer(ADMIN, sid='a-new-one')
        with mock.patch('time.time', return_value=changes.sso.time.time() + 4 * 3600 + 60):
            yield 'admin, old sign-in', 'sign_in_again'
        yield 'admin, computer sign-in', None

    def test_only_the_admin_on_their_own_computer(self):
        for who, code in self.people():
            for name, (call, *args) in self.CALLS.items():
                with self.subTest(who=who, call=name):
                    if who == 'Guest':  # Frappe refuses a Guest before the call; this is the call's own refusal
                        self.assertRaises((fake.PermissionError, fake.AuthenticationError), self.request, call, *args)
                    elif code:
                        said = self.turned_away(code, call, *args)
                        self.assertNotRegex(said, r'@|remind|\d')
                    else:
                        self.assertTrue(self.request(call, *args))

    def test_reading_leaves_everything_as_it_was(self):
        self.version(0, {'remind_hours': 2})
        self.version(1, {'remind_hours': 5})
        self.save(1, 'User', PERSON, changed=[['enabled', '0', '1']])
        state = lambda: copy.deepcopy((self.singles, self.versions, self.tables, self.saved, self.closed, self.records, self.saves))
        before = state()
        with mock.patch.object(fake, 'enqueue', side_effect=AssertionError('a job was started')):
            for name, (call, *args) in self.CALLS.items():
                if name != 'start':
                    call(*args)
            for value in ('99', '', '<b>', None, '4'):
                settings.impact('app', 'remind_hours', value)
            past.history('setting', 'app.remind_hours', '%', None)
        self.assertEqual(state(), before)

    def test_what_somebody_makes_up_is_only_looked_for_as_it_stands(self):
        self.version(0, {'remind_hours': 2})
        self.version(1, {'remind_hours': 5})
        self.assertEqual(len(self.items()), 1)
        for text in ('%', '_', '.*', '[', '\\', "' or 1=1 --", '<script>', '\x00', 'x' * 9000):
            self.assertEqual(self.items(search=text), [], text)
            self.assertEqual(self.items(ref=text), [], text)
        for cursor in ('0001-01-01T00:00:00|~', '2025-12-01|' + 'x' * 9000, '2025-12-01T00:00:00+14:00|v2'):
            self.assertIsInstance(self.items(cursor=cursor), list)
        for cursor in ('__proto__', '2025-13-01|v', "2025-12-01' or 1=1|v", '|~'):
            self.turned_away('cursor_invalid', past.history, 'all', None, None, cursor)
        for page, key in (('__class__', 'x'), ('app', '__class__'), ('app', ''), ('', ''), ('app', 'name')):
            self.turned_away('page_unknown' if page != 'app' else 'setting_unknown', settings.impact, page, key, '1')
        self.assertFalse(self.request(settings.impact, 'app', 'remind_hours', '9' * 5000)['valid'])


for _name in [n for n in dir(history.History) if n.startswith('test')]:
    setattr(TheValues, _name, None)  # theirs run once, there


class TheCounts(home.Site):
    """`needs_you` and `job_map`: the people of the Admin board, whatever sign-in they have."""

    def test_who_gets_them(self):
        off = {'cloud_features': {'admin_alerts': False}}
        support = {'cloud_alerts': {'role': 'Support'}}
        for user, roles, conf, let_in in (
                ('Guest', {'Guest', 'System Manager'}, {}, False), (home.ADMIN, set(), {}, False),
                (home.ADMIN, {'Employee', 'Desk User'}, {}, False), (home.ADMIN, {'HR Manager', 'HR User'}, {}, False),
                (home.ADMIN, {'System Manager'}, {}, True), ('Administrator', {'System Manager'}, {}, True),
                (home.ADMIN, {'System Manager'}, off, False), ('Administrator', {'System Manager'}, off, False),
                (home.ADMIN, {'Support'}, support, True), (home.ADMIN, {'System Manager'}, support, False)):
            self.frappe.session.user, self.roles = user, roles
            self.conf.clear()
            self.conf.update(conf)
            for call in (self.console.needs_you, self.console.job_map):
                with self.subTest(user=user, roles=roles, conf=conf, call=call.__name__):
                    if let_in:
                        self.assertTrue(call())
                    else:
                        self.assertRaises(self.frappe.PermissionError, call)

    def test_no_name_no_record_and_no_value_is_in_them(self):
        """Every text of the two answers is one of this repository's own, a time or a count."""
        for doctype, values in (('Phone Sign-up Request', {'state': 'Identity confirmed', 'requested_at': '2026-12-24 03:00:00'}),
                                ('System Alert', {'status': 'Open', 'severity': 'critical', 'first_seen': '2026-12-22 08:00:00'}),
                                ('Field Site Zone', {'status': 'Proposed', 'site': 'A', 'proposed_on': '2026-12-22 08:00:00'}),
                                ('Field Face Phone', {'state': 'Revoked', 'revocation_lifted': 0, 'revoked_at': '2026-12-19 08:00:00'})):
            self.add(doctype, **values)
        self.stick(4)
        self.singles['Phone App Settings'] = {'remind_hours': '9999'}
        own = {t for q in self.console.QUEUES for t in q[:3]} | {'ok', 'failed'}
        with self.deciding():
            needs = self.queues()[0]
        for queue in needs['queues']:
            for key, value in queue.items():
                if key == 'oldest':
                    self.assertRegex(value or '2026-01-01 00:00:00', r'\A\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\Z')
                else:
                    self.assertTrue(value is None or type(value) is int or value in own, (key, value))
        table = json.dumps(home.jobs.GROUPS)
        for group in self.console.job_map()['groups']:
            for each in [group, *group['jobs']]:
                for value in each.values():
                    self.assertTrue(value is None or isinstance(value, list) or json.dumps(value) in table, value)


for _name in [n for n in dir(home.Site) if n.startswith('test')]:
    setattr(TheCounts, _name, None)


if __name__ == '__main__':
    unittest.main()
