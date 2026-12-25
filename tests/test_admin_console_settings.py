"""The admin console's settings (admin_board/console_settings.py, setting_facts.py), on the seven real settings pages and
the fake site of test_computer_changes.

These checks fail if a setting has no topic, or a fact names a setting that is gone; if anyone but the admin on their own
signed-in computer gets an answer; if looking at a new value writes anything; if what `impact` calls valid is not what a
start takes; or if a count nobody can know is shown.
"""
import copy
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_computer_changes as changes  # noqa: E402  (its fake site; imported as a module so its tests run once, there)

from erpnext_drive_integrations.admin_board import console_settings, setting_facts  # noqa: E402
from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    admin_phone, api, app_settings, approval_rules, face_settings)
from erpnext_drive_integrations.notifications import mail_rules  # noqa: E402

fake, gates, jobs = changes.fake, changes.gates, changes.jobs
ADMIN, PERSON, REASON = changes.ADMIN, changes.PERSON, changes.REASON
KOTLIN = gates.ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core'


def keys():
    return {(page, item[0]) for page, (_doctype, items, _owner) in admin_phone.pages().items() for item in items}


class Console(changes.RealPages):
    """The admin at their computer. `turns_away` is every way of not being that."""

    def setUp(self):
        self.module_rules, self.sites = [], 3
        super().setUp()
        for patch in (mock.patch.object(app_settings, 'value', side_effect=lambda key: app_settings.values()[key]),
                      mock.patch.object(fake.db, 'count', create=True, side_effect=self.count)):
            patch.start()
            self.addCleanup(patch.stop)

    def count(self, doctype, filters=None):
        self.assertEqual((doctype, filters), ('Field Site', {'enabled': 1}))
        if self.sites is None:
            raise OSError('no database')
        return self.sites

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **more):
        if doctype == 'Phone App Module Rule':
            return self.module_rules
        return super().get_all(doctype, filters, fields, pluck, **more)

    def turns_away(self, call, *args):
        fake.local.headers = {}
        with self.subTest('Guest'):
            self.back_to('Guest', sid='Guest')
            self.turned_away('not_allowed', call, *args)
        with self.subTest('not an admin'):
            self.computer(PERSON)
            self.turned_away('not_allowed', call, *args)
        with self.subTest('the built-in account'):
            self.users['Administrator'] = jobs.UserDoc('Administrator', ['System Manager'])
            self.computer('Administrator')
            self.turned_away('not_allowed', call, *args)
        with self.subTest('a password session'):
            self.back_to(ADMIN, sid='never-signed-in-by-the-service')
            self.turned_away('computer_only', call, *args)
        with self.subTest('an app token'):
            self.phone()
            self.turned_away('computer_only', call, *args)
        with self.subTest('an API key'):
            self.back_to(ADMIN)
            fake.local.headers = {'Authorization': 'token a:b'}
            self.turned_away('computer_only', call, *args)
        with self.subTest('an old sign-in'):
            self.back_to(ADMIN)
            with mock.patch('time.time', return_value=changes.sso.time.time() + 4 * 3600 + 60):
                self.turned_away('sign_in_again', call, *args)
        self.back_to(ADMIN)
        self.request(call, *args)


class Facts(unittest.TestCase):
    def test_every_setting_has_a_topic_and_every_fact_a_setting(self):
        self.assertEqual(set(setting_facts.TOPIC), keys())
        for table in (setting_facts.APPLIES, setting_facts.EXAMPLES, setting_facts.AT_SITES):
            self.assertEqual(set(table) - keys(), set())
        self.assertEqual(set(setting_facts.TOPIC.values()), {topic for topic, _title in setting_facts.TOPICS})

    def test_no_setting_is_named_twice(self):
        named = [(page, key) for table in setting_facts._BY_TOPIC.values() for page, text in table.items() for key in text.split()]
        self.assertEqual(len(named), len(set(named)))
        tables = [setting_facts._keys(t) for t in (setting_facts._NOW, setting_facts._NEW_ONES, setting_facts._NEXT_SYNC,
                                                   setting_facts._SERVER_NOW)]
        self.assertEqual(sum(map(len, tables)) + len(setting_facts._ALONE), len(setting_facts.APPLIES), 'each in one list')

    def test_every_setting_says_when_a_new_value_counts(self):
        self.assertEqual(keys() - set(setting_facts.APPLIES), set())

    def test_the_answers_given_one_by_one_are_what_the_code_does(self):
        app = gates.ROOT / 'erpnext_drive_integrations'
        read = lambda name: (app / name).read_text(encoding='utf-8')  # noqa: E731
        mail, check, sync = read('notifications/mail.py'), read('phone_app/number_check.py'), read('custom_hr/face_sync.py')
        for key in ('read', 'sound'):
            self.assertIn(f"limits['mail_{key}_every_seconds'])", mail)
        self.assertIn('ex=int(seconds), nx=True', mail)  # the wait's end is set when it begins
        self.assertIn("expires_in_sec=limits['mail_owners_seconds'])", mail)
        self.assertEqual(mail_rules.LIMITS['mail_owners_seconds'][2], 3600, 'at most an hour')
        self.assertIn("limits['mail_group_max_members'])}", mail)
        beat = check.split('\ndef beat(')[1].split('\ndef ')[0]
        for key in ('receiver_beat_minutes', 'late_hours'):
            self.assertIn(f"signup.settings()['number_check_{key}']", beat)
        self.assertIn("minutes=limits['recheck_stale_minutes'] * tries)", sync)
        self.assertIn('face_service.add_adaptive(', sync)
        self.assertEqual(app_settings.BY_KEY['language'].choices, ('en',), 'a second language needs a real answer here')
        for root, kind in ((app, '*.py'), (KOTLIN.parents[7], '*.kt')):
            for file in root.rglob(kind):
                if 'test' in file.parts or file.name in ('app_settings.py', 'setting_facts.py', 'AppSettings.kt', 'SettingsPreview.kt'):
                    continue
                self.assertNotIn('chat_announcement_posters', file.read_text(encoding='utf-8').lower(), file.name)

    def test_no_inner_code_stands_in_a_settings_text(self):
        """The console, the phone and the settings pages: no refusal code, no function name, no register number. Two settings
        have such words as the values one types."""
        code = re.compile(r'\b[A-Za-z]+_[a-z_0-9]+\b|\b[PS]\d+\b')
        hr = gates.ROOT / 'erpnext_drive_integrations/custom_hr/doctype'
        texts = {**{s.key: f'{s.label} {s.why}' for s in app_settings.SETTINGS + face_settings.SETTINGS}}
        for name in ('phone_app_settings', 'field_face_settings'):
            for field in json.loads((hr / name / f'{name}.json').read_text(encoding='utf-8'))['fields']:
                texts[field['fieldname']] = texts.get(field['fieldname'], '') + ' ' + (field.get('description') or '')
        found = {key: set(code.findall(text)) for key, text in texts.items() if code.search(text)}
        self.assertEqual(found, {'tasks_count': {'to_confirm'}, 'late_signature_kinds': {'check_out'}})

    def test_what_a_phone_gets_later_is_really_sent_to_it(self):
        """`next_sync` and `server_now_phone_later` only for what the start answer or the face sync holds, and the app's core reads."""
        core = '\n'.join(p.read_text(encoding='utf-8') for p in KOTLIN.glob('*.kt'))
        other = {'own_face_hint', 'speed_record_people_off', 'drawn_max_area_m2'}  # own_face, speed_record, drawn_zones
        for page, key in setting_facts._keys(setting_facts._NEXT_SYNC) | setting_facts._keys(setting_facts._SERVER_NOW):
            with self.subTest(page=page, key=key):
                if page == 'face':
                    self.assertNotIn(key, face_settings.SERVER_ONLY)
                elif key not in other:
                    self.assertTrue(app_settings.BY_KEY[key].phone)
                if key not in other and not key.startswith('decision_resend_hours'):  # those come as decision_windows
                    self.assertTrue(f'"{key}"' in core, key)

    def test_what_the_server_uses_from_now_is_read_by_its_code(self):
        app = gates.ROOT / 'erpnext_drive_integrations'
        code = '\n'.join(p.read_text(encoding='utf-8') for p in app.rglob('*.py') if p.name not in (
            'app_settings.py', 'face_settings.py', 'setting_facts.py') and 'patches' not in p.parts)
        for _page, key in setting_facts._keys(setting_facts._SERVER_NOW):
            if key.startswith('speed_record'):
                self.assertTrue('app_settings.speed_record_for(' in code, key)  # reads both
            elif not key.startswith('decision_resend_hours_'):  # made of its kind in presence_rules.window_setting
                self.assertTrue(f"'{key}'" in code, key)

    def test_a_face_limit_a_waiting_capture_keeps_is_not_said_to_count_from_now(self):
        kept = {'match_line', 'match_margin', 'resembles_floor', 'adaptive_templates', 'picks_before_block'}
        for key in kept:
            self.assertIn(setting_facts.facts('face', key)['applies'], ('new_captures', 'next_sync'), key)

    def test_every_page_is_one_record_for_the_company(self):
        found = {d['name']: d for d in (json.loads(p.read_text(encoding='utf-8')) for p in (
            gates.ROOT / 'erpnext_drive_integrations').glob('**/doctype/*/*.json')) if d.get('doctype') == 'DocType'}
        for doctype, _items, _owner in admin_phone.pages().values():
            self.assertEqual(found[doctype].get('issingle'), 1, doctype)


class Settings(Console):
    def read(self, page=None):
        return self.request(console_settings.settings, page)

    def items(self, page=None):
        return {(i['page'], i['key']): i for i in self.read(page)['items']}

    def test_everything_the_pages_hold_and_nothing_else(self):
        items = self.items()
        self.assertEqual(set(items), keys())
        read = {(p['page'], i['key']): i for p in admin_phone.read_settings()['pages'] for i in p['items']}
        for found, item in items.items():
            self.assertEqual({k: item[k] for k in ('label', 'value', 'default', 'range', 'owner_only')},
                             {k: read[found][k] for k in ('label', 'value', 'default', 'range', 'owner_only')})
        self.assertEqual({p for p, _k in self.items('crash')}, {'crash'})
        self.turned_away('page_unknown', console_settings.settings, 'none')

    def test_the_shape_of_each_kind(self):
        items = self.items()
        self.assertEqual(set(items['app', 'remind_hours']), {
            'page', 'key', 'label', 'why', 'example', 'topic', 'value', 'default', 'range', 'kind', 'choices', 'owner_only',
            'changed', 'scope', 'applies'})
        setting = app_settings.BY_KEY['chat_make_task']
        self.assertEqual((items['app', 'chat_make_task']['kind'], items['app', 'chat_make_task']['choices']),
                         ('choice', list(setting.choices)))
        self.assertEqual(items['app', 'remind_hours']['why'], app_settings.BY_KEY['remind_hours'].why)
        self.assertEqual(items['app', 'payslips']['why'], '', 'no sentence is made up')
        self.assertEqual((items['face', 'match_line']['kind'], items['face', 'match_line']['owner_only']), ('number', True))
        self.assertEqual(items['approvals', 'team_setup_approver']['choices'], list(approval_rules.APPROVERS))
        self.assertEqual([items['notifications', k]['kind'] for k in ('day_start', 'notice_mail', 'keep_days')],
                         ['time', 'yes_no', 'number'])
        self.assertEqual([items['app', k]['applies'] for k in (
            'location_max_age_minutes', 'auto_check_out_hours', 'remind_hours', 'check_in_grace_minutes',
            'computer_change_minutes', 'check_in_offline_allowed', 'language')], [
                'stricter_of_both', 'next_checkin', 'next_sync', 'now', 'new_ones', 'server_now_phone_later', 'no_effect'])

    def test_changed_is_a_value_other_than_the_default(self):
        self.assertFalse([k for k, i in self.items().items() if i['changed']])
        self.singles['Phone App Settings'].update(remind_hours='7', chat_pin_announcements='', tasks_soon_days='7.0')
        self.keep()
        self.assertEqual([k for k, i in self.items().items() if i['changed']], [('app', 'remind_hours')])

    def test_accounts_in_a_setting_are_shown_by_name(self):
        self.singles['Phone App Settings'].update(hr_link_trusted_users=f'{PERSON}\ngone@x')
        self.keep()
        people = [gates.Bag(name=PERSON, full_name='Pavan Manager')]
        whole = self.get_all
        with mock.patch.object(fake, 'get_all', side_effect=lambda doctype, *args, **more:
                               people if doctype == 'User' else whole(doctype, *args, **more)):
            found = self.items()['app', 'hr_link_trusted_users']
        self.assertEqual((found['value'], found['changed'], found['owner_only']), ('Pavan Manager\nName not known', True, True))

    def test_no_phone_is_said_to_have_a_version(self):
        answer = self.read()
        self.assertIsNone(answer['rollout'])
        self.assertEqual((answer['version'], len(answer['topics'])), (0, 10))

    def test_a_value_that_is_not_the_one_in_use_is_said(self):
        self.singles['Phone App Settings'].update(remind_hours='999')
        self.singles['Field Face Settings'].update(match_line='0.9')
        self.versions.append(gates.Bag(version=1, settings=json.dumps({'app': {}, 'face': {'match_line': 0.55}})))
        self.keep()
        found = self.read()['problems']
        self.assertEqual([(p['page'], p['key']) for p in found], [('app', 'remind_hours'), ('face', 'match_line')])
        self.assertIn('the default is used', found[0]['message'])
        self.assertIn('changed outside this page', found[1]['message'])
        self.assertEqual([p['page'] for p in self.read('face')['problems']], ['face'])

    def test_a_page_that_cannot_be_read_is_said_never_empty(self):
        real = fake.db.get_singles_dict.side_effect

        def broken(doctype, cast=False):
            if doctype == 'App Crash Settings':
                raise OSError('no table')
            return real(doctype, cast)
        with mock.patch.object(fake.db, 'get_singles_dict', side_effect=broken):
            self.assertEqual(self.read()['problems'], [{'page': 'crash', 'key': None, 'message': 'Could not be read'}])

    def test_only_the_admin_at_their_own_computer(self):
        self.turns_away(console_settings.settings)
        self.turns_away(console_settings.impact, 'app', 'remind_hours', '5')


class Impact(Console):
    def look(self, value, key='remind_hours', page='app'):
        return self.request(console_settings.impact, page, key, value)

    def test_it_writes_nothing(self):
        before = copy.deepcopy((self.singles, self.versions, self.tables, self.records))
        never = mock.Mock(side_effect=AssertionError('a write'))
        with mock.patch.object(changes.SinglePage, 'save', never), mock.patch.object(fake, 'get_doc', never), \
                mock.patch.object(fake.db, 'set_value', never), mock.patch.object(fake.db, 'delete', never), \
                mock.patch.object(fake.db, 'set_single_value', never, create=True), \
                mock.patch.object(fake.db, 'commit', never), mock.patch.object(fake, 'enqueue', never):
            for page, (_doctype, items, _owner) in admin_phone.pages().items():
                for key, _label, _default, _range in items:
                    for value in ('5', '', '999999'):
                        console_settings.impact(page, key, value)
        self.assertEqual((self.singles, self.versions, self.tables, self.records), before)

    def test_what_is_valid_is_what_a_start_takes(self):
        taken = 0
        for page, (_doctype, items, _owner) in admin_phone.pages().items():
            for key, _label, _default, _range in items:
                for value in ('5', 'abc'):
                    seen = self.look(value, key, page)
                    with self.subTest(page=page, key=key, value=value):
                        try:
                            started = self.start(value, key, page)
                        except Exception as refused:  # noqa: BLE001
                            self.assertFalse(seen['valid'], str(refused))
                            self.assertTrue(seen['message'])
                        else:
                            taken += 1
                            self.assertEqual((seen['valid'], seen['message'], seen['after']), (True, None, started['value']))
        self.assertGreater(taken, 30)

    def test_what_it_says(self):
        seen = self.look('5')
        self.assertEqual(seen, {'before': '2', 'after': '5', 'valid': True, 'message': None, 'applies': 'next_sync',
                                'who': {'count': None, 'words': None, 'except_roles': None},
                                'where': {'count': None, 'words': None}, 'warning': None})
        self.assertNotIn('code', fake.local.response)
        bad = self.look('99')
        self.assertEqual((bad['valid'], bad['after']), (False, None))
        self.assertIn('between 1 and 24', bad['message'])
        self.assertNotIn('code', fake.local.response, 'an answer, not a refusal')
        self.assertEqual(self.look('2')['message'], 'This is the value now. Change it first.')
        self.turned_away('setting_unknown', console_settings.impact, 'app', 'none', '1')
        self.turned_away('page_unknown', console_settings.impact, 'none', 'remind_hours', '1')

    def test_a_security_setting_is_never_valid_here(self):
        self.assertEqual((self.look('4', 'lock_misses')['valid'], self.look('4', 'lock_misses')['message']),
                         (False, 'Only the owner can change this security setting.'))
        self.owner = True
        self.assertEqual((self.look('4', 'lock_misses')['valid'], self.look('4', 'lock_misses')['message']),
                         (False, changes.NOT_HERE))
        self.assertIsNone(self.look('4', 'lock_misses')['after'], 'a value the rules would take')
        for key in ('hr_link_trusted_users', 'speed_record_people_off', 'lock_misses'):
            seen = self.look('someone@site.example', key)
            self.assertEqual((seen['valid'], seen['before'], seen['after']), (False, None, None), key)
            self.assertNotIn('@', str(seen), key)

    def test_the_place_setting_warns_only_when_it_gets_stricter(self):
        key = 'location_max_age_minutes'
        seen = self.look('2', key)
        self.assertEqual((seen['warning'], seen['applies'], seen['where']), (
            'More check-ins may be refused in weak GPS.', 'stricter_of_both', {'count': 3, 'words': 'Every active site'}))
        self.assertEqual((self.look('9', key)['warning'], self.look('5', key)['warning']), (None, None))

    def test_a_count_that_cannot_be_read_is_no_zero(self):
        self.sites = None
        self.assertEqual(self.look('2', 'location_max_age_minutes')['where'], {'count': None, 'words': 'Could not be read'})

    def test_roles_with_their_own_modules_keep_them(self):
        self.module_rules = [gates.Bag(role='Field Supervisor', modules='attendance'), gates.Bag(role='Nobody', modules='')]
        self.assertEqual(self.look('attendance', 'modules')['who'], {
            'count': None, 'words': 'Everyone who uses the app', 'except_roles': ['Field Supervisor']})
        self.module_rules = []
        self.assertIsNone(self.look('attendance', 'modules')['who']['except_roles'])


class OnlyReads(unittest.TestCase):
    def test_every_call_is_a_get_and_nothing_here_writes(self):
        for name in ('console_settings', 'console_history'):
            source = (gates.ROOT / f'erpnext_drive_integrations/admin_board/{name}.py').read_text(encoding='utf-8')
            self.assertEqual(set(re.findall(r'@frappe\.whitelist\((.*)\)', source)), {"methods=['GET']"})
            for word in ('.save(', '.insert(', 'set_value(', 'ignore_permissions', 'allow_guest', 'db.sql', '.delete(',
                         'commit(', 'get_doc('):
                self.assertNotIn(word, source, name)


if __name__ == '__main__':
    unittest.main()
