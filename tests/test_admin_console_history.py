"""The admin console's history (admin_board/console_history.py) on the fake site of test_computer_changes, with the
Activity Log lines written by the real writers.

These checks fail if anyone but the admin on their own computer reads it; if a line that is not in an exact form gets a
before and an after; if a mail address (a sign-in name) is shown in any field; if one change is shown twice or lost between two pages; if a wildcard
works in the search; if an undo is offered for a security setting or a value that has changed since; or if one of our
own admin records without a change history is not named.
"""
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_console_settings as console  # noqa: E402  (its helpers; imported as a module so its tests run once, there)

from erpnext_drive_integrations.admin_board import console_history  # noqa: E402
from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    admin_phone, admin_tools, app_settings, computer_changes, site_zones)

fake, gates = console.fake, console.gates
ADMIN, ADMIN2, PERSON = console.ADMIN, console.changes.ADMIN2, console.PERSON
CHANGE, VERSION = console.changes.CHANGE, console.changes.VERSION
NAMES = {ADMIN: 'Asha Admin', ADMIN2: 'Bela Boss', PERSON: 'Pavan Manager', 'Administrator': 'Administrator'}
LABELS = {'members': 'Supervisors and approvers', 'assets': 'Permitted machines', 'radius_m': 'Allowed radius'}


class History(console.Console):
    def setUp(self):
        self.saved, self.closed = [], []
        super().setUp()
        self.at = gates.NOW[0] - datetime.timedelta(days=1)
        meta = mock.Mock(get_label=LABELS.get)
        patch = mock.patch.object(fake, 'get_meta', create=True, return_value=meta)
        patch.start()
        self.addCleanup(patch.stop)

    # ---------- the records ----------
    def when(self, minutes=0, seconds=0):
        return self.at + datetime.timedelta(minutes=minutes, seconds=seconds)

    def version(self, minutes, app=None, face=None, by=ADMIN):
        self.versions.append(gates.Bag(name=f'V{len(self.versions) + 1}', version=len(self.versions) + 1, changed_by=by,
                                       changed_at=self.when(minutes), settings=json.dumps({'app': app or {}, 'face': face or {}})))

    def save(self, minutes, doctype, name, by=ADMIN, **data):
        self.saved.append(gates.Bag(name=f'F{len(self.saved)}', ref_doctype=doctype, docname=name, owner=by,
                                    creation=self.when(minutes), data=json.dumps(data)))

    def log(self, minutes, write, *args, **kwargs):
        """A line as its real writer writes it."""
        write(*args, **kwargs)
        self.records[-1].update(name=f'L{len(self.records)}', creation=self.when(minutes, 1))

    def close(self, minutes, because='saved', page='app', key='remind_hours', before='2', after='5', by=ADMIN):
        self.closed.append(gates.Bag(name=f'C{len(self.closed)}', user=by, setting_page=page, setting_key=key,
                                     before_value=before, new_value=after, reason='asked by the site', closed_because=because,
                                     closed_at=self.when(minutes, 2)))

    def get_all(self, doctype, filters=None, fields=None, pluck=None, or_filters=None, order_by=None, limit=None, **more):
        if doctype == 'User' and filters is None:
            return [gates.Bag(name=k, full_name=v) for k, v in NAMES.items()]
        rows = {VERSION: self.versions, 'Version': self.saved, 'Activity Log': self.records, CHANGE: self.closed}.get(doctype)
        if rows is None or pluck or (doctype == VERSION and not (filters or {}).get('changed_at')):
            return super().get_all(doctype, filters, fields, pluck, **more)
        found = [r for r in rows if all(self.fits(r.get(k), v) for k, v in filters.items())]
        if or_filters:
            found = [r for r in found if any(r['subject'].startswith(like[:-1]) for _f, _l, like in or_filters)]
        field = order_by.split()[0]
        return sorted(found, key=lambda r: r[field], reverse=True)[:limit]

    @staticmethod
    def fits(value, want):
        if not isinstance(want, list):
            return value == want
        return value in want[1] if want[0] == 'in' else value <= want[1]

    def read(self, *args, **kwargs):
        return self.request(console_history.history, *args, **kwargs)

    def items(self, *args, **kwargs):
        return self.read(*args, **kwargs)['items']


class WhoReads(History):
    def test_only_the_admin_at_their_own_computer(self):
        self.turns_away(console_history.history)

    def test_an_unknown_list_or_page_is_refused(self):
        self.turned_away('scope_unknown', console_history.history, 'secrets')
        with self.assertRaisesRegex(fake.ValidationError, '^This part of the history was not found. Open the history again.$'):
            self.request(console_history.history, 'secrets')
        for cursor in ('abc', '2026-99-99|v1', '|', '%'):
            self.turned_away('cursor_invalid', console_history.history, 'all', None, None, cursor)
        self.assertEqual(self.items(cursor='9999-12-31T23:59:59|~'), [])


class Settings(History):
    def one_change(self, **more):
        self.version(0, {'remind_hours': 2, 'lock_misses': 5})
        self.version(10, dict({'remind_hours': 5, 'lock_misses': 5, 'payslips': 'yes'}, **more))
        self.singles['Phone App Settings'].update(remind_hours='5')
        self.keep()

    def test_one_change_is_one_item_with_its_reason(self):
        self.one_change()
        self.close(10)
        self.log(10, admin_phone.record, ADMIN, 'setting app.remind_hours: 2 -> 5', 'asked by the site', (
            'Started on the computer signed in at 2026-12-23 09:00:00 (sign-in abcdef123456), confirmed on the key phone '
            'signed in at 2026-12-22 08:00:00 (sign-in fedcba654321). '))
        found, = self.items()
        self.assertEqual(found, {
            'id': 'v2:app.remind_hours', 'at': str(self.when(10)), 'scope': 'setting', 'before': '2', 'after': '5',
            'title': 'Hours between reminders of waiting items', 'by': 'Asha Admin', 'reason': 'asked by the site',
            'source': 'Computer and key phone', 'page': 'app', 'key': 'remind_hours',
            'undo': {'page': 'app', 'key': 'remind_hours', 'value': '2'}})
        self.assertEqual((self.items('person'), self.items('site')), ([], []))

    def test_the_first_version_and_a_new_setting_are_nobodys_change(self):
        self.one_change()
        self.assertEqual([i['key'] for i in self.items()], ['remind_hours'])

    def test_undo_only_for_a_plain_setting_that_still_has_the_value(self):
        self.one_change(lock_misses=4)
        self.singles['Phone App Settings'].update(lock_misses='4')
        self.keep()
        undo = {i['key']: i['undo'] for i in self.items()}
        self.assertEqual(undo, {'lock_misses': None, 'remind_hours': {'page': 'app', 'key': 'remind_hours', 'value': '2'}})
        self.singles['Phone App Settings'].update(remind_hours='6')
        self.keep()
        self.assertEqual([i['undo'] for i in self.items()], [None, None])

    def test_an_undo_can_be_started_as_it_is_offered(self):
        self.one_change()
        undo = self.items()[0]['undo']
        started = self.start(undo['value'], undo['key'], undo['page'])
        self.assertEqual((started['before'], started['value']), ('5', '2'))
        self.assertEqual(self.singles['Phone App Settings']['remind_hours'], '5', 'nothing was changed')

    def test_the_other_pages_come_from_the_change_history(self):
        self.save(1, 'App Crash Settings', 'App Crash Settings', changed=[['retention_days', 30, 60]])
        self.save(2, 'Notification Service Settings', 'x', changed=[['approval_amounts', 'old-private', 'new-private']])
        self.save(3, 'Phone App Settings', 'x', changed=[['remind_hours', 2, 5]],
                  added=[['module_rules', {'role': 'HR User', 'modules': 'attendance\nhr'}], ['module_rules', {'role': 'X', 'modules': 'hr'}]],
                  removed=[['module_rules', {'role': 'HR User', 'modules': 'attendance'}], ['module_rules', {'role': 'X', 'modules': 'hr'}]])
        items = self.items()
        self.assertEqual([(i['title'], i['before'], i['after']) for i in items], [
            ('Modules shown to the role HR User', 'attendance', 'attendance\nhr'), ('approval_amounts', None, None),
            ('Days a crash report is kept', '30', '60')])
        self.assertNotIn('private', json.dumps(items), 'no value of a field that is no setting of the console')

    def test_a_role_put_on_the_modules_table_or_taken_off_it_says_which(self):
        self.save(1, 'Phone App Settings', 'x', added=[['module_rules', {'role': 'HR User', 'modules': 'attendance\nhr'}]],
                  removed=[['module_rules', {'role': 'X', 'modules': 'hr'}]])
        self.assertEqual({(i['title'], i['before'], i['after']) for i in self.items()}, {
            ('Modules shown to the role HR User', None, 'Put on: attendance, hr'),
            ('Modules shown to the role X', 'Taken off: hr', None)})

    def test_a_row_of_the_modules_by_role_edited_where_it_stands(self):
        self.save(1, 'Phone App Settings', 'x', row_changed=[
            ['module_rules', 0, 'abc', [['modules', 'attendance<br>hr', 'attendance<br>hr<br>drive']]], ['other', 0, 'b', [['x', 1, 2]]]])
        found, = self.items()
        self.assertEqual((found['title'], found['before'], found['after'], found['undo']),
                         ('Modules by role, row 1: modules', 'attendance\nhr', 'attendance\nhr\ndrive', None))

    def test_the_reason_of_another_value_is_not_this_changes(self):
        self.save(1, 'App Crash Settings', 'App Crash Settings', changed=[['retention_days', 30, '1,060']])
        self.log(1, admin_phone.record, ADMIN, 'setting crash.retention_days: 30 -> 60', 'some reason')
        self.assertEqual({(i['after'], i['reason']) for i in self.items()}, {('1,060', None), ('60', 'some reason')})
        self.records.clear()
        self.log(1, admin_phone.record, ADMIN, 'setting crash.retention_days: 30 -> 1060', 'the right one')
        self.assertEqual([(i['after'], i['reason']) for i in self.items()], [('1,060', 'the right one')])

    def test_people_in_a_setting_are_shown_by_name(self):
        self.version(0, {'hr_link_trusted_users': []})
        self.version(1, {'hr_link_trusted_users': [PERSON, 'gone@x']})
        self.assertEqual(self.items()[0]['after'], 'Pavan Manager\nName not known')

    def test_no_undo_where_accounts_are_shown_as_names(self):
        """Not even if the setting were no security setting: a name is no account, and two people may have one name."""
        for number, users in enumerate(([], [PERSON], [ADMIN2])):
            self.version(number, {'speed_record_people_off': users})
        self.singles['Phone App Settings'].update(speed_record_people_off=ADMIN2)
        self.keep()
        with mock.patch.object(app_settings, 'OWNER_ONLY', ()), mock.patch.dict(NAMES, {ADMIN2: NAMES[PERSON]}):
            self.assertEqual([(i['after'], i['undo']) for i in self.items()], [('Pavan Manager', None)] * 2)

    def test_no_undo_from_a_line_alone(self):
        self.log(1, admin_phone.record, ADMIN, 'setting app.remind_hours: 3 -> 2', 'some reason')
        self.keep()
        found, = self.items()
        self.assertEqual((found['before'], found['after'], found['undo']), ('3', '2', None))

    def test_stopped_with_not_me(self):
        self.close(5, because='not_me')
        self.log(5, computer_changes._log, ADMIN, 'stopped with "Not me"', f'Started by {ADMIN}. Nothing was changed.')
        found, = self.items()
        self.assertEqual((found['before'], found['after'], found['undo'], found['page']), (None, None, None, 'app'))
        self.assertIn('stopped with "Not me"', found['title'])


class Lines(History):
    """The Activity Log alone."""

    def one(self, *args, write=admin_phone.record):
        self.records.clear()
        self.log(1, write, *args)
        self.keep()
        return self.items()[0]

    def test_a_setting_line_as_the_phone_writes_it(self):
        found = self.one(ADMIN, 'setting face.match_line: 0.5 -> 0.55', 'the owner. asked')
        self.assertEqual((found['before'], found['after'], found['reason'], found['source'], found['page'], found['key']),
                         ('0.5', '0.55', 'the owner. asked', 'Key phone', 'face', 'match_line'))
        found = self.one(ADMIN, 'setting signup.request_expiry_hours: None -> 5.0', 'because of it')
        self.assertEqual((found['before'], found['after']), ('72', '5'), 'an empty value stood for the default')

    def test_what_is_not_exact_gets_no_values(self):
        for text in ('setting app.chat_pinned_rooms: a -> b -> c', 'setting app.chat_pinned_rooms: ' + 'x' * 100 + ' -> y' * 1 + 'z' * 60,
                     'setting app.remind_hours: 2', 'setting app.gone_long_ago: 2 -> 3', 'something else -> here'):
            with self.subTest(text=text[:40]):
                found = self.one(ADMIN, text, 'some reason')
                self.assertEqual((found['before'], found['after'], found['undo']), (None, None, None))
                self.assertTrue(found['title'])
        self.assertEqual(self.one(ADMIN, 'setting app.gone_long_ago: 2 -> 3', 'some reason')['title'],
                         'setting app.gone_long_ago: 2 -> 3')

    def test_a_person(self):
        for text, title in ((f'{PERSON}: add role HR User', 'Pavan Manager: role HR User given'),
                            (f'{PERSON}: remove role HR User', 'Pavan Manager: role HR User taken away'),
                            (f'{PERSON}: account off', 'Pavan Manager: company system access turned off'),
                            (f'{PERSON}: account on', 'Pavan Manager: company system access turned on')):
            found = self.one(ADMIN, text, 'left the company')
            self.assertEqual((found['scope'], found['title'], found['reason']), ('person', title, 'left the company'))
        steps = {name: {'outcome': 'done'} for name in ('face_phones', 'phone_key', 'sessions')}
        found = self.one(ADMIN, PERSON, steps, 'lost the phone', [], write=admin_tools.record)
        self.assertEqual((found['title'], found['reason']), ('Pavan Manager: blocked', 'lost the phone'))

    def test_a_site_and_a_zone(self):
        found = self.one(ADMIN, 'save_site North yard', 'new gate added')
        self.assertEqual((found['scope'], found['title'], found['reason']), ('site', 'North yard: site setup saved', 'new gate added'))
        found = self.one(ADMIN, 'ZONE-1 retired', 'moved away', write=site_zones._record)
        self.assertEqual((found['scope'], found['title'], found['reason']), ('site', 'ZONE-1 retired', 'moved away'))

    def test_no_sign_in_name_is_ever_shown(self):
        self.save(3, 'User', PERSON, by='gone@x', changed=[['enabled', 1, 0], ['email', PERSON, 'new@x']],
                  added=[['roles', {'role': 'HR User'}]])
        self.save(4, 'Field Site', 'North', changed=[['note', PERSON, 'gone@x']], added=[['members', {'user': 'gone@x', 'team_role': 'Approver'}]])
        self.log(5, admin_phone.record, ADMIN, f'something about {PERSON}', f'write to {ADMIN2} or gone@x.')
        self.log(6, computer_changes.record_tried, ADMIN2, 'change_not_yours', f'The change was started by {ADMIN} on it.')
        self.close(7, by='gone@x')
        text = json.dumps(self.read())
        self.assertNotIn('@', text)
        for shown in ('Bela Boss', 'Name not known', '(a mail address, not shown).', 'Pavan Manager: company system access turned off'):
            self.assertIn(shown, text)
        self.assertNotIn('(sign-in name)', text)

    def test_no_field_ever_holds_a_mail_address(self):
        """Every record that can name somebody, with an account whose name is itself an address, one without a name, one that
        is gone, and lists of them."""
        odd, bare, gone = 'odd@site.example', 'bare@site.example', 'gone@site.example'
        everybody = [PERSON, odd, bare, gone]
        listed = '\n'.join(everybody)
        member = dict(team_role=f'Lead {gone}', department=odd, enabled=0)
        with mock.patch.dict(NAMES, {odd: 'other@site.example', bare: None}):
            self.version(0, {'hr_link_trusted_users': [], 'chat_pinned_rooms': ['#gate@site.example']})
            self.version(1, {'hr_link_trusted_users': everybody, 'chat_pinned_rooms': ['#gate@site.example', '#stores']}, by=odd)
            self.save(2, 'User', odd, by=bare, changed=[['enabled', 1, 0]], added=[['roles', {'role': f'Role {gone}'}]])
            self.save(3, 'Field Site', f'North {gone}', by=gone, changed=[['note', listed.replace('\n', '<br>'), ', '.join(everybody)]],
                      added=[['members', dict(member, user=user, verifier=bare)] for user in everybody] + [['assets', {'asset': odd}]],
                      removed=[['members', dict(member, user=ADMIN2, verifier=odd)]],
                      row_changed=[['members', 0, 'a', [['user', bare, gone], ['verifier', odd, PERSON]]]])
            self.log(4, admin_phone.record, odd, f'{bare}: add role HR User', f'<{gone}>, ({odd}); "{PERSON}"')
            self.log(5, admin_phone.record, ADMIN, f'save_site East {gone}', f'asked by mailto:{bare}')
            self.log(6, admin_phone.record, ADMIN, f'something about {listed}', listed)
            self.log(7, site_zones._record, ADMIN, f'ZONE-1 retired {odd}', gone)
            self.log(8, admin_phone.record, ADMIN, f'setting app.hr_link_trusted_users: {gone} -> {listed}', bare)
            self.log(9, admin_tools.record, ADMIN, bare, {n: {'outcome': 'done'} for n in ('face_phones', 'phone_key', 'sessions')}, gone, [])
            self.log(9.5, admin_phone.record, ADMIN, 'a line cut short by someone@', None)
            self.close(10, key='chat_pinned_rooms', before='#gate@site.example', after='#stores', by=bare)
            self.close(11, because='not_me', by=gone)
            self.singles['Phone App Settings'].update(chat_pinned_rooms='#stores')
            self.keep()
            answer = self.read()
        self.assertGreater(len(answer['items']), 18)
        for item in answer['items']:
            for field, value in item.items():
                self.assertNotIn('@', json.dumps(value), (item['id'], field))
        items = {i['title']: i for i in answer['items']}
        self.assertEqual({t for t in items if 'access turned off' in t}, {'Name not known: company system access turned off'})
        note, = (i for i in answer['items'] if i['title'].endswith(': note'))
        self.assertEqual(note['before'], 'Pavan Manager\nName not known\nName not known\n(a mail address, not shown)')
        self.assertEqual(note['after'], 'Pavan Manager, Name not known, Name not known, (a mail address, not shown)')
        self.assertEqual(note['title'][:35], 'North (a mail address, not shown): ')
        rooms = [i for i in answer['items'] if i['key'] == 'chat_pinned_rooms']
        self.assertEqual([(i['after'], i['undo']) for i in rooms][:1], [('#stores', None)], 'the value before is not all shown: not offered')


class PeopleAndSites(History):
    def test_a_role_and_its_line_are_one_item(self):
        self.save(1, 'User', PERSON, added=[['roles', {'role': 'HR User'}]], changed=[['last_ip', '1', '2']])
        self.log(1, admin_phone.record, ADMIN, f'{PERSON}: add role HR User', 'new task')
        self.save(30, 'User', PERSON, removed=[['roles', {'role': 'HR User'}]])
        self.assertEqual([(i['title'], i['reason'], i['source']) for i in self.items('person')], [
            ('Pavan Manager: role HR User taken away', None, 'Change history'),
            ('Pavan Manager: role HR User given', 'new task', 'Key phone')])
        self.assertEqual(len(self.items('person', PERSON)), 2)
        self.assertEqual(self.items('person', ADMIN2), [])

    def test_the_line_of_another_person_or_time_is_another_item(self):
        self.save(1, 'User', PERSON, added=[['roles', {'role': 'HR User'}]])
        self.log(1, admin_phone.record, ADMIN2, f'{PERSON}: add role HR User', 'new task')
        self.log(9, admin_phone.record, ADMIN, f'{PERSON}: add role HR User', 'new task')
        self.assertEqual(len(self.items()), 3)

    def test_two_lines_within_seconds_are_two_changes(self):
        for minutes, reason in ((1, 'first try'), (1.1, 'second try')):
            self.log(minutes, admin_phone.record, ADMIN, 'save_site North', reason)
        self.assertEqual([i['reason'] for i in self.items()], ['second try', 'first try'])

    def test_a_site_whose_list_was_written_again_shows_only_what_changed(self):
        kept = {'user': ADMIN2, 'team_role': 'Approver', 'enabled': 1}
        self.save(1, 'Field Site', 'North', changed=[['radius_m', 100.0, 150.0]], added=[
            ['members', dict(kept, name='b')], ['members', {'user': PERSON, 'team_role': 'Supervisor', 'department': 'Civil', 'enabled': 1}],
            ['assets', {'asset': 'Crane 1'}]], removed=[['members', dict(kept, name='a')], ['assets', {'asset': 'Crane 2'}]],
            row_changed=[['members', 1, 'c', [['enabled', 1, 0]]]])  # Frappe counts rows from 0
        self.log(1, admin_phone.record, ADMIN, 'save_site North', 'new supervisor')
        items = self.items('site', 'North')
        self.assertEqual({(i['title'], i['before'], i['after']) for i in items}, {
            ('North: Allowed radius', '100', '150'), ('North: Permitted machines', None, 'Put on: Crane 1'),
            ('North: Permitted machines', 'Taken off: Crane 2', None),
            ('North: Supervisors and approvers', None, 'Put on: Pavan Manager (Supervisor, Civil)'),
            ('North: Supervisors and approvers, row 2', '1', '0')})
        self.assertEqual({i['reason'] for i in items}, {'new supervisor'})

    def test_a_broken_record_is_left_out(self):
        for data in ('', 'no json', '[]', '{"changed": 5, "added": [[1]], "removed": [["roles", "x"]]}'):
            self.saved.append(gates.Bag(name='B', ref_doctype='User', docname=PERSON, owner=ADMIN, creation=self.at, data=data))
        self.assertEqual(self.items(), [])


class Pages(History):
    def walk(self, *args):
        found, cursor, calls = [], None, 0
        while True:
            answer = self.read(*args, cursor=cursor)
            self.assertLessEqual(len(answer['items']), console_history.PAGE)
            found += answer['items']
            cursor, calls = answer['next'], calls + 1
            self.assertLess(calls, 60, 'the pages come to an end')
            if cursor is None:
                return found

    def test_every_change_once_and_in_order(self):
        for number in range(130):
            self.save(number, 'User', PERSON, added=[['roles', {'role': f'Role {number}'}]])
            if number % 3 == 0:
                self.log(number, admin_phone.record, ADMIN, f'{PERSON}: add role Role {number}', 'reason %d' % number)
        for limit in (200, 20, 7):
            with self.subTest(limit=limit), mock.patch.object(console_history, 'FETCH', limit):
                found = self.walk()
                self.assertEqual([i['title'].split()[4] for i in found], [str(n) for n in reversed(range(130))])
                self.assertEqual(sum(i['reason'] is not None for i in found), 44)

    def test_many_rows_in_the_same_second_do_not_stop_it(self):
        for number in range(60):
            self.save(0, 'User', PERSON, added=[['roles', {'role': f'Role {number}'}]])
        self.save(-60, 'User', PERSON, added=[['roles', {'role': 'Old'}]])
        with mock.patch.object(console_history, 'FETCH', 5):
            self.assertEqual(len(self.walk()), 61)

    def test_a_page_never_ends_between_a_change_and_its_line(self):
        for second, role in ((0, 'A'), (2, 'B'), (4, 'C'), (60, 'D')):
            self.save(second / 60, 'User', PERSON, added=[['roles', {'role': role}]])
        self.log(2 / 60, admin_phone.record, ADMIN, f'{PERSON}: add role A', 'the reason')  # written at second 3
        with mock.patch.object(console_history, 'FETCH', 3):
            found = self.walk()
        self.assertEqual([(i['title'][-7:], i['reason']) for i in found],
                         [('D given', None), ('C given', None), ('B given', None), ('A given', 'the reason')])

    def test_the_search_is_letter_by_letter(self):
        for number, name in enumerate(('100% North', '100x North', 'a_b', 'axb')):
            self.log(number, admin_phone.record, ADMIN, f'save_site {name}', 'five or more')
        self.assertEqual([i['title'] for i in self.items(search='100%')], ['100% North: site setup saved'])
        self.assertEqual([i['title'] for i in self.items(search='A_B')], ['a_b: site setup saved'])
        self.assertEqual(len(self.items(search='asha admin')), 4)
        self.assertEqual(self.items(search='%'), self.items(search='100%'))
        with mock.patch.object(console_history, 'FETCH', 2):
            self.assertEqual(len(self.walk('all', None, '100')), 2, 'also when it is far back')


class Gaps(unittest.TestCase):
    # Kept as records themselves, or work and traffic, not something an admin sets.
    NO_ADMIN_FACT = {
        'System Alert', 'LocalSend Transfer', 'Mailbox Administration', 'Thin Client Session', 'App Request',
        'Computer Change Request', 'Personal Data Case', 'Full Rights Window', 'Field Attendance Earlier Verifier', 'Field Face Attempt', 'Field Face Change',
        'Field Face Enrolment', 'Field Fence Event', 'Field Site Boundary Point', 'Phone App Settings Version',
        'Phone Approval Request', 'File Link Event', 'App Request Trace', 'Mobile Push Send', 'Notification Record',
        'KYC Amendment Change', 'Response Request', 'Response Request Event', 'Response Request Key',
        'Vendor Onboarding Document', 'Vendor Onboarding Person', 'App Crash Report', 'Team Task', 'Team Task Scope Item',
        'Team Task Step',
        'File Request', 'File Request Event', 'Kept Mail File', 'Mail Written To',  # P397: work, with a trail of its own
        'Mail File', 'Mail Sending', 'Mail Hand Over', 'Mail Queued', 'ERP Mail', 'ERP Mail File',  # P182: a mail's files and what became of it, written by the server only
        'Mail Count',  # P17: numbers of mails between colleagues, written by the server only
        'File Kind',  # P182: what a file is, by its fingerprint; no name and no person
        'Desktop Release', 'Desktop Update List',  # P198: each approved list is itself the record
        'Archived File', 'Archive Request',  # P397: written by the archive only
        'Admin Record Line', 'Admin Record State',  # P398: the record of what administrators do, chained and sealed itself
        'Outside Access Event', 'Outside Access Person', 'Outside Access Project',  # P414: written by the server only; the first is the trail itself
        'Field Missing Attendance',  # P416: written by the server only; the Activity Log has each act, a version would show HR's reason
        'Outside Access Browser',  # P415: written by the server only
        'Unfinished Paper',  # P417: written by the server only; the paper it names has its own history
        'Unfinished Paper Role',  # P417: rows of Unfinished Paper Type, whose history shows them
        'Purchase Date Right',  # P418: rows of Purchase Date Settings, whose history shows them
        'Unsaved Form',  # a person's own unsaved form, encrypted; nobody else reads it
        'Outside Access Note',  # P414: the reader's own words, encrypted; nobody of the company reads them
        'Owner Record',  # P398: one sealed text; every change of it is a line in the Activity Log
        'Help Request', 'Help Attempt',  # P347: who asked, who took it and how it ended are the record itself
        'PC Fault Report',  # P198: written by the PCs and the daily deletion only; nobody edits or deletes it on a screen
        'Thin Client Key',  # written by its proof or its approval
        'Computer Sign-in', 'Computer Sign-in Wrong Code',  # P422: one row for each start and each wrong code, written by the server only; nobody edits them on a screen
        'Thin Client Released Start'}  # the last: registered by the release itself

    def test_every_record_of_ours_without_a_history_is_named_or_no_admin_fact(self):
        ours = [json.loads(p.read_text(encoding='utf-8')) for p in (
            gates.ROOT / 'erpnext_drive_integrations').glob('**/doctype/*/*.json')]
        without = {d['name'] for d in ours if d.get('doctype') == 'DocType' and not d.get('track_changes')}
        named = {doctype for doctype, _what, _why in console_history.GAPS}
        self.assertEqual(without, named | self.NO_ADMIN_FACT)
        self.assertEqual(named & self.NO_ADMIN_FACT, set())
        # The one list no other page writes down: the page must not send anybody to a history that is not there.
        self.assertEqual({doctype: why for doctype, _what, why in console_history.GAPS}['Response Rule'],
                         'No history is kept. Only who changed it last can be seen, not what it was before.')


if __name__ == '__main__':
    unittest.main()
