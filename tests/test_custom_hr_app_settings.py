"""custom-hr: the phone app's settings from the server (P141), the start answer (P142, M3) and the download page open
before sign-in (P143; owner, 1 December 2026). One test (or more) per rule, each failing without its code.

The rules run for real (app_settings, app_start, app_release, domain, checkout); only Frappe is faked where a module
needs it. The live part (the Desk page, a phone at its next start, the page from a phone with no account) is the test
site's.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

from erpnext_drive_integrations.custom_hr import app_settings as a  # noqa: E402
from erpnext_drive_integrations.custom_hr import app_start, domain, mail_reach  # noqa: E402

FACE = {'match_line': 0.45, 'days_without_sync_stop': 2}


class Ranges(unittest.TestCase):
    def test_defaults_apply_when_nothing_is_stored(self):
        values = a.resolve({})
        self.assertEqual(values['lock_away_minutes'], 3)
        self.assertEqual(values['modules'], ['cockpit', 'tasks', 'inbox', 'chat', 'mail', 'hr'])
        self.assertEqual(values['date_format'], 'dd-MMM-yy')
        self.assertEqual(values['time_format'], '24h')
        self.assertEqual(values['auto_check_out_hours'], 12)
        self.assertEqual(values['location_max_age_minutes'], 5)

    def test_every_kind_is_checked_on_save(self):
        refused = {'lock_away_minutes': 31, 'lock_misses': 2, 'photo_max_side_px': 2000, 'remind_hours': '1.5',
                   'chat_keep_days': True, 'language': 'fr', 'time_format': '13h', 'payslips': 'maybe',
                   'modules': 'cockpit\nfiles', 'tasks_count': 'overdue\nlater', 'mail_company_domains': 'not a domain',
                   'chat_pinned_rooms': 'general', 'latest_app_version': 'v 1', 'latest_app_sha256': 'abc',
                   'auto_check_out_hours': 0, 'location_max_age_minutes': 31, 'app_download_per_hour': 10}
        for key, raw in refused.items():
            with self.subTest(key=key), self.assertRaises(a.SettingError):
                a.check(a.BY_KEY[key], raw)
        self.assertEqual(a.check(a.BY_KEY['payslips'], 0), 'no')
        self.assertEqual(a.check(a.BY_KEY['mail_company_domains'], 'Example.COM, b.example.org'),
                         ['example.com', 'b.example.org'])
        self.assertEqual(a.check(a.BY_KEY['chat_pinned_rooms'], '#site-a:chat.example.com'), ['#site-a:chat.example.com'])

    def test_p363_the_date_formats_are_the_apps_in_the_same_order(self):
        import re
        kt = (ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/AppSettings.kt').read_text(encoding='utf-8')
        listed = re.search(r'val DATE_FORMATS = listOf\((.*)\)', kt).group(1)
        self.assertEqual(tuple(re.findall(r'"([^"]+)"', listed)), a.DATE_FORMATS)
        self.assertEqual(re.search(r'OneOf\("date_format", "B63", "[^"]+", "([^"]+)"', kt).group(1), a.DEFAULTS['date_format'])
        for choice in ('dd-MMM-yy', 'd MMM yyyy', 'dd-MM-yyyy', 'dd/MM/yyyy', 'yyyy-MM-dd'):
            self.assertEqual(a.check(a.BY_KEY['date_format'], choice), choice)
        with self.assertRaises(a.SettingError):
            a.check(a.BY_KEY['date_format'], 'MM/dd/yyyy')
        self.assertEqual(a.resolve_leniently({'date_format': 'MM/dd/yyyy'})[0]['date_format'], 'dd-MMM-yy')

    def test_p363_an_untouched_old_default_moves_and_a_choice_stays(self):
        import importlib
        from unittest import mock
        name = 'erpnext_drive_integrations.custom_hr.patches.date_format_new_default'

        def run(stored, *versions):
            writes = {}
            frappe = types.ModuleType('frappe')
            frappe.db = types.SimpleNamespace(set_single_value=lambda doctype, key, v: writes.__setitem__(key, v))
            frappe.get_all = lambda doctype, fields: [
                {'name': n, 'settings': v if isinstance(v, str) else json.dumps({'app': v, 'face': {}})}
                for n, v in enumerate(versions, 1)]
            frappe.log_error = lambda title, message: logged.append(f'{title} {message}')
            with mock.patch.dict(sys.modules, {'frappe': frappe}), \
                    mock.patch.object(a, '_stored', return_value=(stored, [])):
                sys.modules.pop(name, None)
                importlib.import_module(name).execute()
                sys.modules.pop(name, None)
            return writes
        logged = []
        old, new = {'date_format': 'd MMM yyyy'}, {'date_format': 'dd-MMM-yy'}
        self.assertEqual(run(old, old, {}), new, 'a saved page that never held another format')
        self.assertEqual(run({}), {}, 'a fresh or never saved page: the default applies')
        self.assertEqual(run({'date_format': 'dd/MM/yyyy'}, old), {}, 'another choice')
        self.assertEqual(run(old, {'date_format': 'dd/MM/yyyy'}, old), {}, 'chosen back on purpose')
        self.assertEqual(run(old, old, new, old), {}, 'run again: a later choice of the old look stays')
        self.assertEqual(logged, [])
        # A version that cannot be read never stops the migrate: it is skipped and named, without what it holds.
        for bad in ('{"app": {"secret-x"', '["secret-x"]', '{"app": "secret-x"}'):
            logged.clear()
            self.assertEqual(run(old, old, bad), new, bad)
            self.assertEqual(len(logged), 1)
            self.assertTrue(logged[0].endswith('Phone App Settings Version: 2'), logged[0])
            self.assertNotIn('secret-x', logged[0])
            self.assertEqual(run(old, bad, {'date_format': 'dd/MM/yyyy'}), {}, 'a choice after a bad row still counts')
        self.assertIn(name, (ROOT / 'erpnext_drive_integrations/patches.txt').read_text(encoding='utf-8').splitlines())

    def test_p310_each_value_held_twice_is_one_setting_with_its_default_range_and_refusal(self):
        # P310 (proposal 9, phase 1): one default (today's value), one range, refused outside it on save, and sent to the
        # phone in bootstrap's settings, so phone and server can no longer disagree.
        from erpnext_drive_integrations.custom_hr import face_settings
        self.assertEqual(a.resolve({})['tasks_soon_days'], 7)
        self.assertEqual(a.check(a.BY_KEY['tasks_soon_days'], '30'), 30)
        for raw in (0, 31, '7.5', True):
            with self.subTest(raw=raw), self.assertRaises(a.SettingError):
                a.check(a.BY_KEY['tasks_soon_days'], raw)
        window = face_settings.BY_KEY['face_count_window_days']
        self.assertEqual((window.default, window.low, window.high, window.owner_only), (7, 7, 30, True))
        previous = dict(face_settings.DEFAULTS)
        with self.assertRaisesRegex(face_settings.SettingError, 'only the owner'):
            face_settings.validate(dict(previous, face_count_window_days=14), previous, owner=False)
        self.assertEqual(face_settings.validate(dict(previous, face_count_window_days=14), previous, owner=True)['face_count_window_days'], 14)
        self.assertEqual(face_settings.resolve({})['face_count_window_days'], 7)
        for raw in (6, 31):
            with self.subTest(raw=raw), self.assertRaises(face_settings.SettingError):
                face_settings.resolve({'face_count_window_days': raw})
        face = face_settings.resolve({'face_count_window_days': '14'})
        out = a.phone_values(a.resolve({'tasks_soon_days': 10}), face, roles_that_exist=set())
        self.assertEqual((out['tasks_soon_days'], out['face_count_window_days']), (10, 14))

    def test_a_role_that_does_not_exist_is_refused_on_save(self):
        with self.assertRaises(a.SettingError) as caught:
            a.check(a.BY_KEY['chat_announcement_posters'], 'HR User\nNobody', existing_roles={'HR User'})
        self.assertEqual(caught.exception.code, 'role_unknown')

    def test_the_trusted_linkers_are_named_accounts(self):
        # #391 (owner's agent's review of 0b557e1a, 2): named accounts, never roles; owner only; empty by default.
        setting = a.BY_KEY['hr_link_trusted_users']
        self.assertEqual((setting.default, setting.kind, setting.owner_only, setting.phone), ([], 'users', True, False))
        self.assertEqual(a.check(setting, 'hrhead@example.com\n'), ['hrhead@example.com'])
        with self.assertRaises(a.SettingError):
            a.check(setting, 'two words')
        self.assertNotIn('hr_link_trusted_roles', a.BY_KEY)
        # A name newly put on the list must be an existing, enabled account; one already on it may stay.
        with self.assertRaises(a.SettingError) as caught:
            a.trusted_users_problem(['head@x', 'new@x'], [], {'head@x'})
        self.assertEqual(caught.exception.code, 'user_unknown')
        a.trusted_users_problem(['head@x', 'left@x'], ['left@x'], {'head@x'})
        cut = a.BY_KEY['hr_link_stamp_since']
        self.assertEqual((cut.default, cut.owner_only, cut.phone), ('', True, False))
        self.assertEqual(a.check(cut, '2026-12-18 09:00:00'), '2026-12-18 09:00:00')
        for wrong in ('yesterday', '2026-13-45 99:99:99', '2026-02-30 09:00:00'):  # impossible dates are refused
            with self.assertRaises(a.SettingError):
                a.check(cut, wrong)

    def test_a_release_needs_both_its_version_and_its_checksum(self):
        with self.assertRaises(a.SettingError) as caught:
            a.resolve({'latest_app_version': '1.4.0'})
        self.assertEqual(caught.exception.code, 'release_incomplete')
        values = a.resolve({'latest_app_version': '1.4.0', 'latest_app_sha256': 'A' * 64})
        self.assertEqual(values['latest_app_sha256'], 'a' * 64)

    def test_security_settings_are_the_owners(self):
        for key in ('lock_away_minutes', 'lock_misses', 'offline_lock_hours', 'photo_max_side_px', 'key_unused_days',
                    'latest_app_sha256'):
            self.assertIn(key, a.OWNER_ONLY)
        with self.assertRaises(a.SettingError) as caught:
            a.validate({'lock_away_minutes': 10}, {'lock_away_minutes': 3}, owner=False)
        self.assertEqual(caught.exception.code, 'owner_only')
        self.assertEqual(a.validate({'lock_away_minutes': 10}, {'lock_away_minutes': 3}, owner=True)['lock_away_minutes'], 10)
        # An admin may change the rest without touching the owner's numbers.
        self.assertEqual(a.validate({'remind_hours': 4, 'lock_away_minutes': 3}, {'lock_away_minutes': 3})['remind_hours'], 4)
        # An empty entry stands for the default: leaving it empty is no change, and emptying a field is no way around.
        self.assertEqual(a.validate({'lock_away_minutes': None}, {})['lock_away_minutes'], 3)
        with self.assertRaises(a.SettingError):
            a.validate({'lock_away_minutes': ''}, {'lock_away_minutes': 10})

    def test_signed_approvals_are_switched_off_by_the_owner_only(self):
        # P217 (S10): decision_signature is the owner's. O1 (`no` only on a test site) was replaced by the owner's
        # exception (owner, 14 December 2026: "ok"): the owner may save `no` on any site until the signing app ships.
        for key in ('decision_signature', 'decision_signature_seconds', 'decision_web_view_unsigned'):
            self.assertIn(key, a.OWNER_ONLY)
        self.assertEqual([a.DEFAULTS[k] for k in ('decision_signature', 'decision_signature_seconds',
                                                  'decision_web_view_unsigned')], ['yes', 120, 'no'])
        # O2 (owner, 11 December 2026): no switch of its own; an Apple sign-in follows apple_signin_approvals.
        self.assertNotIn('decision_apple_unsigned', a.DEFAULTS)
        self.assertEqual(a.validate({'decision_signature': 'no'}, {}, owner=True)['decision_signature'], 'no')
        with self.assertRaises(a.SettingError) as caught:
            a.validate({'decision_signature': 'no'}, {}, owner=False)
        self.assertEqual(caught.exception.code, 'owner_only')
        # Back on is the owner's too (an admin cannot end the owner's exception early, or start it).
        with self.assertRaises(a.SettingError) as caught:
            a.validate({'decision_signature': 'yes'}, {'decision_signature': 'no'}, owner=False)
        self.assertEqual(caught.exception.code, 'owner_only')
        for bad in (29, 601):
            with self.assertRaises(a.SettingError):
                a.check(a.BY_KEY['decision_signature_seconds'], bad)
        # MD, 11 December 2026: the app's own resend of a signed decision, the owner's number.
        self.assertIn('decision_resend_hours', a.OWNER_ONLY)
        self.assertEqual(a.DEFAULTS['decision_resend_hours'], 24)
        for bad in (0, 73):
            with self.assertRaises(a.SettingError):
                a.check(a.BY_KEY['decision_resend_hours'], bad)
        # Third review, 3: a payout resent after a server failure only with the owner's yes.
        self.assertIn('pay_resend_after_rollback', a.OWNER_ONLY)
        self.assertEqual(a.DEFAULTS['pay_resend_after_rollback'], 'no')

    def test_a_bad_stored_value_falls_back_key_by_key(self):
        found, bad = a.resolve_leniently({'lock_misses': 99, 'remind_hours': 4, 'latest_app_version': '1.4.0'})
        self.assertEqual((found['lock_misses'], found['remind_hours']), (5, 4))
        self.assertEqual(found['latest_app_version'], '')  # a release without its checksum offers none
        self.assertEqual(bad, ['lock_misses', 'latest_app_version'])

    def test_a_security_value_written_around_the_page_is_held_at_the_newest_version(self):
        found = a.resolve({'lock_misses': 9, 'remind_hours': 4})
        held = a.held_back(found, {'lock_misses': 5, 'remind_hours': 2})
        self.assertEqual(held, ['lock_misses'])
        self.assertEqual((found['lock_misses'], found['remind_hours']), (5, 4))  # only the owner's numbers
        self.assertEqual(a.held_back(a.resolve({}), None), [])

    def test_a_rule_between_settings_never_looks_like_a_change_around_the_page(self):
        # Second review of #487, 4: a version saved before the rule (no pins, fallback no), and pins written away.
        from unittest import mock
        pin = 'A' * 43 + '='
        for stored, version, fallback, held, bad in (
                ({'private_network_fallback': 'no'}, {'private_network_fallback': 'no', 'private_network_pins': []},
                 'yes', [], ['private_network_fallback']),
                ({'private_network_fallback': 'no'}, {'private_network_fallback': 'no', 'private_network_pins': [pin]},
                 'no', ['private_network_pins'], []),
                ({}, {'private_network_fallback': 'no', 'private_network_pins': []},
                 'yes', ['private_network_fallback'], ['private_network_fallback'])):
            with mock.patch.object(a, '_stored', return_value=(stored, None)), \
                    mock.patch.object(a, 'newest_record', return_value={'app': version}):
                report = {}
                self.assertEqual(a.values(report=report)['private_network_fallback'], fallback, version)
                self.assertEqual((report['held'], report['bad']), (held, bad), version)

    def test_a_version_saved_under_older_limits_is_never_held_P311(self):
        # Owner, 21 December 2026: every kind at most 24 hours. A version saved under the old 0-72 keeps no 72 alive.
        from unittest import mock
        stored = {'decision_resend_hours_attendance': 72}
        with mock.patch.object(a, '_stored', return_value=(stored, None)), \
                mock.patch.object(a, 'newest_record', return_value={'app': dict(stored)}):
            report = {}
            self.assertEqual(a.values(report=report)['decision_resend_hours_attendance'], 24)
        self.assertEqual((report['bad'], report['held']), (['decision_resend_hours_attendance'], []))
        found = a.resolve({})
        self.assertEqual(a.held_back(found, {'decision_resend_hours_attendance': '6'}), ['decision_resend_hours_attendance'])
        self.assertEqual(found['decision_resend_hours_attendance'], 6, 'a value inside the limits is held, as a number')

    def test_the_stricter_of_then_and_now(self):
        self.assertEqual(a.stricter(5, 2), 2)
        self.assertEqual(a.stricter(2, 5), 2)

    def test_no_setting_decides_who_gets_the_face_files(self):
        # G1 (owner, 1 December 2026): a project manager never gets them; a setting could hand them back.
        self.assertNotIn('face_part_roles', a.BY_KEY)
        self.assertNotIn('field_app_roles', a.BY_KEY)


class FaceApprovalAndSignOut(unittest.TestCase):
    # MDD-3 (10 December 2026): two admin yes/no settings, no by default, sent to the app; not the owner's.
    KEYS = ('face_approve_on_phone', 'signout_on_unauthorized_client')

    def test_both_default_to_no_reach_the_phone_and_are_the_admins(self):
        out = a.phone_values(a.resolve({}), {})
        for key in self.KEYS:
            setting = a.BY_KEY[key]
            self.assertEqual((setting.kind, setting.default, setting.owner_only, setting.phone),
                             ('yes_no', 'no', False, True), key)
            self.assertEqual(out[key], 'no', key)
        out = a.phone_values(a.resolve({'face_approve_on_phone': 1, 'signout_on_unauthorized_client': 'yes'}), {})
        self.assertEqual([out[k] for k in self.KEYS], ['yes', 'yes'])

    def test_only_yes_or_no_is_accepted_and_an_admin_may_change_them(self):
        for key in self.KEYS:
            with self.subTest(key=key), self.assertRaises(a.SettingError):
                a.check(a.BY_KEY[key], 'maybe')
        values = a.validate({'face_approve_on_phone': 'yes', 'signout_on_unauthorized_client': 'yes'}, owner=False)
        self.assertEqual([values[k] for k in self.KEYS], ['yes', 'yes'])


class RecordDayOnPhone(unittest.TestCase):
    # P243 (R18): HR records an exception's worked day on the key phone only when the owner says yes (turning it
    # on reverses the owner's rule of 1 December 2026, so it is the owner's, not the admin's).
    def test_no_by_default_sent_to_the_phone_and_the_owners(self):
        setting = a.BY_KEY['exception_record_day_on_phone']
        self.assertEqual((setting.kind, setting.default, setting.owner_only, setting.phone),
                         ('yes_no', 'no', True, True))
        self.assertEqual(a.phone_values(a.resolve({}), {})['exception_record_day_on_phone'], 'no')
        # The owner, 14 December 2026: merged off; the stored field starts at no too.
        fields = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/'
                                    'phone_app_settings.json').read_text(encoding='utf-8'))['fields']
        [field] = [f for f in fields if f['fieldname'] == 'exception_record_day_on_phone']
        self.assertEqual(field['default'], 'no')
        self.assertEqual(a.validate({'exception_record_day_on_phone': 'yes'}, owner=True)
                         ['exception_record_day_on_phone'], 'yes')
        with self.assertRaises(a.SettingError) as refused:
            a.validate({'exception_record_day_on_phone': 'yes'}, owner=False)
        self.assertEqual(refused.exception.code, 'owner_only', 'the admin cannot turn it on')
        with self.assertRaises(a.SettingError):
            a.check(setting, 'maybe')


class HrAttendanceOnPhone(unittest.TestCase):
    # Q4 (owner's answer on #383): HR marks and corrects days on the key phone only when the owner says yes; the phone
    # reads it to offer "Mark a day".
    def test_no_by_default_sent_to_the_phone_and_the_owners(self):
        setting = a.BY_KEY['hr_attendance_on_phone']
        self.assertEqual((setting.kind, setting.default, setting.owner_only, setting.phone),
                         ('yes_no', 'no', True, True))
        self.assertEqual(a.phone_values(a.resolve({}), {})['hr_attendance_on_phone'], 'no')
        fields = json.loads((ROOT / 'erpnext_drive_integrations/custom_hr/doctype/phone_app_settings/'
                                    'phone_app_settings.json').read_text(encoding='utf-8'))['fields']
        [field] = [f for f in fields if f['fieldname'] == 'hr_attendance_on_phone']
        self.assertEqual((field['default'], field['permlevel']), ('no', 1))
        with self.assertRaises(a.SettingError) as refused:
            a.validate({'hr_attendance_on_phone': 'yes'}, owner=False)
        self.assertEqual(refused.exception.code, 'owner_only', 'the admin cannot turn it on')


class PhoneAnswer(unittest.TestCase):
    def test_the_answer_is_flat_with_the_face_numbers_under_their_own_names(self):
        out = a.phone_values(a.resolve({}), FACE)
        self.assertEqual(out['match_line'], 0.45)
        self.assertEqual(out['days_without_sync_stop'], 2)
        self.assertEqual(out['lock_away_minutes'], 3)
        self.assertTrue(all(not isinstance(v, dict) for v in out.values()))

    def test_keys_without_a_value_and_the_servers_own_are_left_out(self):
        out = a.phone_values(a.resolve({}), {})
        for key in ('mail_company_domains', 'latest_app_version', 'latest_app_sha256', 'app_download_per_hour'):
            self.assertNotIn(key, out)
        out = a.phone_values(a.resolve({'mail_company_domains': 'example.com', 'latest_app_version': '1.4.0',
                                        'latest_app_sha256': 'b' * 64}), {})
        self.assertEqual(out['mail_company_domains'], ['example.com'])
        # The release reaches the app as bootstrap's own field, only while the page offers it (app_start).
        self.assertNotIn('latest_app_version', out)
        self.assertNotIn('latest_app_sha256', out)

    def test_the_app_reads_its_resend_window_from_the_settings_b95(self):
        from erpnext_drive_integrations.custom_hr import face_settings
        stored = {s.key: (1 if s.default == 'yes' else 0) if s.kind == 'yes_no' else s.default for s in a.SETTINGS}
        face = face_settings.resolve({s.key: str(s.default) for s in face_settings.SETTINGS})
        out = a.phone_values(a.resolve(dict(stored, decision_resend_hours='48')), face, roles_that_exist=set())
        self.assertEqual((out['decision_resend_hours'], out['decision_signature_seconds']), (48, 120))

    def test_every_value_has_the_type_api_md_gives_it(self):
        # S1 on #225 (2 December 2026): the app read yes/no as true/1 and would have fallen back to every default. The
        # table in API.md names each key's type; here the server's real answer is held to it, key by key, with what
        # an admin or a script may have stored (1, True, '12', 12.0) in place of the clean values.
        from erpnext_drive_integrations.custom_hr import face_settings
        api = (HR / 'API.md').read_text(encoding='utf-8')
        table = api[api.index('#### Each value of `settings` and its type'):]
        table = table[:table.index('\n### ')]
        documented = {}
        for line in table.splitlines():
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if len(cells) == 4 and cells[0].startswith('`') and cells[0] != '`Key`':
                documented[cells[0].strip('`')] = cells[1]
        stored = {s.key: (1 if s.default == 'yes' else 0) if s.kind == 'yes_no' else
                  str(s.default) if s.kind == 'number' else s.default for s in a.SETTINGS}
        stored['mail_company_domains'] = 'Example.COM'
        face = face_settings.resolve({s.key: str(s.default) for s in face_settings.SETTINGS})
        out = a.phone_values(a.resolve(stored), face, roles_that_exist={'HR User'})
        self.assertEqual(set(out), set(documented), 'every key sent is in the table, and only those')
        words = {'whole number': lambda v: type(v) is int, 'decimal number': lambda v: type(v) is float,
                 'text, `"yes"` or `"no"`': lambda v: v in ('yes', 'no'), 'text': lambda v: type(v) is str,
                 'list of texts': lambda v: type(v) is list and all(type(x) is str for x in v)}
        for key, value in out.items():
            self.assertIn(documented[key], words, key)
            self.assertTrue(words[documented[key]](value), f'{key}: {value!r} is not a {documented[key]}')
        for s in a.SETTINGS:
            if s.phone:
                kind = {'number': 'whole number', 'yes_no': 'text, `"yes"` or `"no"`', 'choice': 'text'}.get(
                    s.kind, 'list of texts')
                self.assertEqual(documented[s.key], kind, s.key)
        for s in face_settings.SETTINGS:
            if s.phone:  # P355: a server-only face number (`report_close_margin`) is never sent
                self.assertEqual(documented[s.key], 'decimal number' if s.kind is float else 'whole number', s.key)
        self.assertEqual(out['mail_company_domains'], ['example.com'])
        self.assertEqual(a.phone_values(a.resolve({'payslips': True, 'leave_apply': '0'}), {})['payslips'], 'yes')

    def test_modules_by_role(self):
        rules = [('Field Supervisor', ['tasks', 'inbox']), ('HR User', ['hr', 'tasks'])]
        self.assertEqual(a.modules_for({'Field Supervisor'}, ['cockpit'], rules), ['tasks', 'inbox'])
        self.assertEqual(a.modules_for({'Field Supervisor', 'HR User'}, ['cockpit'], rules), ['tasks', 'inbox', 'hr'])
        self.assertEqual(a.modules_for({'Employee'}, ['cockpit', 'mail'], rules), ['cockpit', 'mail'])
        with self.assertRaises(a.SettingError):
            a.module_rule('Field Supervisor', '', {'Field Supervisor'})
        with self.assertRaises(a.SettingError):
            a.module_rule('Nobody', 'tasks', {'Field Supervisor'})

    def test_roles_that_do_not_exist_on_the_site_are_left_out_of_the_default(self):
        self.assertEqual(a.DEFAULTS['chat_announcement_posters'], ['HR User'])  # no role made up for the default
        self.assertEqual(a.phone_values(a.resolve({}), {}, roles_that_exist={'HR User'})['chat_announcement_posters'],
                         ['HR User'])
        self.assertEqual(a.phone_values(a.resolve({}), {}, roles_that_exist=set())['chat_announcement_posters'], [])
        # On save only a role someone chose is checked; the default's role passes even before the site has it.
        self.assertEqual(a.check(a.BY_KEY['chat_announcement_posters'], 'HR User', existing_roles=set()), ['HR User'])


class SettingsInForce(unittest.TestCase):
    def test_a_capture_is_judged_by_the_settings_in_force_when_it_was_taken(self):
        t0, t1 = datetime(2026, 12, 1, 8), datetime(2026, 12, 1, 12)
        first = a.snapshot_text(a.resolve({}), FACE)
        second = a.snapshot_text(a.resolve({'location_max_age_minutes': 2}), FACE)
        current = {'app': a.resolve({'location_max_age_minutes': 2}), 'face': FACE}
        versions = [(t0, first), (t1, second)]
        self.assertEqual(a.in_force_values(versions, datetime(2026, 12, 1, 10), current)['app']['location_max_age_minutes'], 5)
        self.assertEqual(a.in_force_values(versions, datetime(2026, 12, 1, 13), current)['app']['location_max_age_minutes'], 2)
        # Before the first version: the current settings.
        self.assertEqual(a.in_force_values(versions, datetime(2026, 11, 30), current)['app']['location_max_age_minutes'], 2)
        self.assertEqual(a.in_force_values([], datetime(2026, 12, 1), current), current)

    def test_a_key_added_after_a_version_has_its_current_value(self):
        old = json.dumps({'app': {'lock_misses': 4}, 'face': {}})
        current = {'app': a.resolve({}), 'face': FACE}
        got = a.in_force_values([(datetime(2026, 12, 1), old)], datetime(2026, 12, 2), current)
        self.assertEqual(got['app']['lock_misses'], 4)
        self.assertEqual(got['app']['time_format'], '24h')
        self.assertEqual(got['face'], FACE)

    def test_a_synced_capture_follows_the_setting_too(self):
        from erpnext_drive_integrations.custom_hr import face_offline
        now = datetime(2026, 12, 1, 9)
        with self.assertRaises(domain.RuleError) as caught:
            face_offline.offline_time(now, now - timedelta(hours=1), 0, now - timedelta(hours=1, minutes=3), 3,
                                      lambda at: timedelta(minutes=2))
        self.assertEqual(caught.exception.code, 'location_old')
        self.assertIn('2 minutes', str(caught.exception))
        self.assertEqual(face_offline.offline_time(now, now - timedelta(hours=1), 0,
                                                   now - timedelta(hours=1, minutes=3), 3)[0],
                         now - timedelta(hours=1))  # the default, 5 minutes

    def test_the_location_age_follows_the_setting(self):
        now = datetime(2026, 12, 1, 9)
        with self.assertRaises(domain.RuleError) as caught:
            domain.capture_time(now, now - timedelta(minutes=3), freshness=timedelta(minutes=2))
        self.assertEqual(caught.exception.code, 'location_old')
        self.assertIn('2 minutes', str(caught.exception))
        self.assertEqual(domain.capture_time(now, now - timedelta(minutes=3))[0], now)  # the default, 5 minutes
        seen = []
        domain.capture_time(now, now, freshness=lambda at: seen.append(at) or timedelta(minutes=5))
        self.assertEqual(seen, [now])  # judged at the capture's time

    def test_the_automatic_check_out_is_the_one_fixed_at_the_check_in(self):
        check_in = datetime(2026, 12, 1, 8)
        with self.assertRaises(domain.RuleError) as caught:
            domain.checkout_time(check_in, check_in + timedelta(hours=9), check_in + timedelta(hours=8))
        self.assertEqual(caught.exception.code, 'closed_automatically')
        self.assertIn('8 hours', str(caught.exception))
        self.assertEqual(domain.checkout_time(check_in, check_in + timedelta(hours=11)), check_in + timedelta(hours=11))


class ProxyNetworkRestriction(unittest.TestCase):
    def test_a_restrict_ip_naming_the_proxy_network_is_found(self):
        from erpnext_drive_integrations.operations import release_checks as r
        net = '10.44.0.0/24'
        for named in ('10.44.', '10.44.0.7', '10.44.0.0/16', '192.168.1.1, 10.44.0', '10.4'):
            self.assertTrue(r.names_network(named, net), named)
        for other in ('', None, '192.168.', '10.45.', '10.44.1.0/24', '10.440'):
            self.assertFalse(r.names_network(other, net), other)
        self.assertTrue(r.names_network('10.', '10.0.0.0/8'))  # a large network by its range


class StartAnswer(unittest.TestCase):
    def test_the_organisations_words_most_senior_first(self):
        self.assertEqual(app_start.role_words({'System Manager', 'HR Manager'}), ['Admin', 'HR Head'])
        self.assertEqual(app_start.role_words({'HR User'}), ['HR Exec'])
        self.assertEqual(app_start.role_words({'HR User', 'HR Manager'}), ['HR Head'])
        self.assertEqual(app_start.role_words(set(), approver=True), ['Project Manager'])
        self.assertEqual(app_start.role_words(set(), engineer=True, supervisor=True), ['Engineer', 'Supervisor'])
        self.assertEqual(app_start.role_words({'Employee'}), [])

    def test_a_person_reaches_the_account_they_sign_in_as_and_its_groups(self):
        accounts = [
            {'id': 'a', '@type': 'User', 'name': 'site-office', 'emailAddress': 'site-office@example.com',
             'memberGroupIds': {'g2': True, 'g1': True, 'g3': False}},
            {'id': 'g1', '@type': 'Group', 'name': 'accounts', 'emailAddress': 'accounts@example.com'},
            {'id': 'g2', '@type': 'Group', 'name': 'noreply@example.com'},
            {'id': 'g3', '@type': 'Group', 'name': 'hr', 'emailAddress': 'hr@example.com'},
            {'id': 'b', '@type': 'User', 'name': 'other', 'emailAddress': 'other@example.com'}]
        # The login from `cloud_mail_logins` (a shared login here), else the person's own address.
        logins = mail_reach.logins_by_address(['pm@example.com', 'eng@example.com'], {'pm@example.com': 'site-office'})
        self.assertEqual(logins, {'pm@example.com': 'site-office', 'eng@example.com': 'eng@example.com'})
        self.assertEqual(mail_reach.addresses(accounts, 'Site-Office'),
                         ['site-office@example.com', 'accounts@example.com', 'noreply@example.com'])
        self.assertEqual(mail_reach.addresses(accounts, 'site-office@example.com')[0], 'site-office@example.com')
        self.assertEqual(mail_reach.addresses(accounts, 'eng@example.com'), [])  # no account: no mailbox
        self.assertEqual(mail_reach.addresses(accounts, None), [])

    def test_the_copied_login_table_is_the_mail_alerts_one(self):
        # JOIN NOTE (mail_reach): the same rules as notifications/mail_rules.logins_by_address on the mail branch.
        self.assertEqual(mail_reach.logins_by_address(['x@example.com', 'Administrator'], {'y@example.com': 'z', 'w': ''}),
                         {'x@example.com': 'x@example.com', 'y@example.com': 'z'})


class FakeCache:
    def __init__(self):
        self.store = {}

    def get_value(self, key):
        return self.store.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.store[key] = value


class DownloadPage(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.logged = []
        fake = types.ModuleType('frappe')
        fake.whitelist = lambda **kw: (lambda fn: fn)
        fake.cache = FakeCache()
        fake.get_site_path = lambda *parts: str(self.folder.joinpath(*parts[1:]))
        fake.log_error = lambda title=None, message=None: self.logged.append((title, message))
        self.saved = {name: sys.modules.get(name) for name in ('frappe', 'erpnext_drive_integrations.custom_hr.app_release')}
        sys.modules['frappe'] = fake
        sys.modules.pop('erpnext_drive_integrations.custom_hr.app_release', None)
        import importlib  # a fresh copy on this test's fake Frappe (a plain `from ... import` would reuse the last one)
        self.release = importlib.import_module('erpnext_drive_integrations.custom_hr.app_release')
        self.addCleanup(self.restore)

    def restore(self):
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def offer(self, version, sha):
        a_values = a.resolve({'latest_app_version': version, 'latest_app_sha256': sha})
        original = a.values
        a.values = lambda: a_values
        self.addCleanup(setattr, a, 'values', original)

    def test_the_file_is_offered_only_while_it_matches_its_checksum(self):
        (self.folder / 'app-release').mkdir()
        data = b'release'
        (self.folder / 'app-release' / 'app-1.4.0.apk').write_bytes(data)
        self.offer('1.4.0', hashlib.sha256(data).hexdigest())
        found = self.release.current_release()
        self.assertEqual((found['version'], found['name'], found['size']), ('1.4.0', 'app-1.4.0.apk', 7))
        self.offer('1.4.0', 'c' * 64)
        self.assertIsNone(self.release.current_release())
        self.assertEqual(self.logged[-1][1], 'app-1.4.0.apk')
        self.assertIsNone(self.release.current_release())
        self.assertEqual(len(self.logged), 1)  # the mismatch is logged once an hour, not on every request
        self.offer('1.5.0', hashlib.sha256(data).hexdigest())  # no such file
        self.assertIsNone(self.release.current_release())

    def test_the_page_is_self_contained_and_escapes_what_it_shows(self):
        text = self.release.page_html({'version': '1.4.0<x>', 'sha256': 'd' * 64, 'size': 5 * 1024 * 1024,
                                       'name': 'app-1.4.0.apk'}, 'https://erp.example.com/app-download',
                                      '/app-download/app.apk', '<svg></svg>')
        self.assertNotIn('<script', text.lower())
        self.assertNotIn('/assets/', text)
        self.assertIn('1.4.0&lt;x&gt;', text)
        self.assertIn('d' * 64, text)
        self.assertIn('href="/app-download/app.apk"', text)
        self.assertIn('<svg></svg>', text)
        empty = self.release.page_html(None, 'https://erp.example.com/app-download', '/app-download/app.apk', None)
        self.assertIn('No release is offered', empty)
        self.assertIn('https://erp.example.com/app-download', empty)  # the address when no QR library is there
        self.assertNotIn('app.apk"', empty)

    def test_only_a_plain_version_makes_a_file_name(self):
        self.assertEqual(self.release.file_name('1.4.0'), 'app-1.4.0.apk')
        for bad in ('', None, '../x', '1.4.0/..', 'a b'):
            self.assertIsNone(self.release.file_name(bad))


class Records(unittest.TestCase):
    def test_the_settings_page_has_every_setting_with_its_default_and_owner_level(self):
        doc = json.loads((HR / 'doctype/phone_app_settings/phone_app_settings.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in doc['fields']}
        for setting in a.SETTINGS:
            field = fields[setting.key]
            self.assertEqual(field.get('permlevel', 0), 1 if setting.owner_only else 0, setting.key)
            default = '\n'.join(setting.default) if isinstance(setting.default, list) else str(setting.default)
            self.assertEqual(field.get('default', ''), default, setting.key)
            self.assertIn(setting.range_text(), field['description'], setting.key)
            if setting.key.startswith('private_network'):   # the owner agrees to one text, not two
                self.assertIn(setting.why.lower(), field['description'].lower(), setting.key)
        self.assertEqual(fields['module_rules']['options'], 'Phone App Module Rule')
        self.assertTrue(doc['issingle'] and doc['track_changes'])
        writers = {p['role'] for p in doc['permissions'] if p.get('write')}
        self.assertEqual(writers, {'System Manager'})

    def test_settings_versions_are_never_edited(self):
        doc = json.loads((HR / 'doctype/phone_app_settings_version/phone_app_settings_version.json').read_text(encoding='utf-8'))
        self.assertFalse(any(p.get('write') or p.get('create') or p.get('delete') for p in doc['permissions']))
        self.assertTrue(next(f for f in doc['fields'] if f['fieldname'] == 'version').get('unique'))

    def test_a_tasks_trail_is_kept_from_rest_and_the_desk_for_all_but_system_managers(self):
        # P141 review: trace_visible_to is applied by the app call; Frappe strips a permlevel-1 field elsewhere.
        doc = json.loads((ROOT / 'erpnext_drive_integrations/team_tasks/doctype/team_task/team_task.json')
                         .read_text(encoding='utf-8'))
        trail = next(f for f in doc['fields'] if f['fieldname'] == 'trail')
        self.assertEqual(trail.get('permlevel'), 1)
        level_one = [p for p in doc['permissions'] if p.get('permlevel') == 1]
        self.assertEqual([(p['role'], p.get('read'), p.get('write')) for p in level_one], [('System Manager', 1, None)])
        # Every field of a trail row too, so a list or report with child columns cannot read them.
        step = json.loads((ROOT / 'erpnext_drive_integrations/team_tasks/doctype/team_task_step/team_task_step.json')
                          .read_text(encoding='utf-8'))
        self.assertTrue(step['fields'])
        self.assertEqual({f['fieldname']: f.get('permlevel') for f in step['fields']},
                         {f['fieldname']: 1 for f in step['fields']})
        hooks = (ROOT / 'erpnext_drive_integrations/team_tasks/hooks.py').read_text(encoding='utf-8')
        self.assertIn('"Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_query"', hooks)
        self.assertIn('"Team Task Step": "erpnext_drive_integrations.team_tasks.permissions.step_has_permission"', hooks)

    def test_the_readme_lists_every_setting(self):
        text = (HR / 'README.md').read_text(encoding='utf-8')
        for key in a.BY_KEY:
            self.assertIn(f'| `{key}`', text, key)

    def test_only_the_page_and_the_file_pass_the_sign_in_gateway(self):
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text())['http']
        page, file = http['routers']['cloud-native-app-download'], http['routers']['cloud-native-app-file']
        self.assertIn('Path(`/app-download`)', page['rule'])
        self.assertIn('Path(`/app-download/app.apk`)', file['rule'])
        for router in (page, file):
            self.assertIn('Method(`GET`)', router['rule'])
            self.assertNotIn('PathPrefix', router['rule'])
            self.assertNotIn('cloud-native-auth', router['middlewares'])
            self.assertIn('cloud-native-clean-headers', router['middlewares'])
        self.assertTrue(http['middlewares']['cloud-native-app-download']['replacePath']['path'].endswith(
            'custom_hr.app_release.page'))
        self.assertTrue(http['middlewares']['cloud-native-app-file']['replacePath']['path'].endswith(
            'custom_hr.app_release.file'))



class PrivateNetworkPins(unittest.TestCase):
    """P241 B73 and B74 (#225 Part E, owner 21 December 2026): owner only, sent to the phone, pins checked."""

    def test_fallback_and_pins(self):
        fallback, pins = a.BY_KEY['private_network_fallback'], a.BY_KEY['private_network_pins']
        self.assertEqual((fallback.default, fallback.owner_only, fallback.phone), ('yes', True, True))
        self.assertEqual((pins.default, pins.owner_only, pins.phone), ([], True, True))
        good = ['A' * 43 + '=', 'b+/' + 'c' * 40 + '=']
        self.assertEqual(a.check(pins, '\n'.join(good)), good)
        self.assertIsNone(a.check(pins, ''))
        for bad in (['A' * 44], ['A' * 42 + '=='], ['A' * 43 + '=', 'x'], ['A' * 42 + c + '=' for c in 'BCDEF']):
            with self.assertRaises(a.SettingError, msg=bad) as refused:
                a.check(pins, bad)
            self.assertEqual(refused.exception.code, 'setting_out_of_range')
        with self.assertRaises(a.SettingError) as refused:
            a.check(pins, ['A' * 44])
        self.assertEqual(str(refused.exception), 'Each pin must be 44 characters, as the operator gave it.')
        with self.assertRaises(a.SettingError):   # 44 characters, and no 32 bytes end in this one
            a.check(pins, ['A' * 42 + 'B='])

    def test_bootstrap_asks_whether_this_phone_can_join(self):
        # Review of #487, 1; the rule itself is tested in tests/test_private_network.py (`open_to`).
        from unittest import mock
        import erpnext_drive_integrations.private_network as package
        asked = []
        for can in (True, False):
            phone = types.SimpleNamespace(open_to=lambda user, values: asked.append((user, values)) or can)
            frappe = types.SimpleNamespace(get_roles=lambda user: ['Employee'])
            values = a.resolve({'private_network': 'yes'})
            with mock.patch.dict(sys.modules, {'frappe': frappe, package.__name__ + '.phone': phone}), \
                    mock.patch.object(package, 'phone', phone, create=True), \
                    mock.patch.object(a, '_stored', return_value=({}, [])), \
                    mock.patch.object(a, '_existing_roles', return_value=set()), \
                    mock.patch.object(a, 'settings_version', return_value=1), \
                    mock.patch('erpnext_drive_integrations.custom_hr.face_settings.values', return_value=FACE), \
                    mock.patch.object(a, 'values', return_value=values):
                self.assertEqual(a.for_phone('worker@example.com')['settings']['private_network'],
                                 'yes' if can else 'no')
            self.assertEqual(asked[-1], ('worker@example.com', values))

    def test_no_waiting_for_the_company_network_without_pins(self):
        pin = 'A' * 43 + '='
        with self.assertRaises(a.SettingError) as refused:
            a.resolve({'private_network_fallback': 'no'})
        self.assertEqual(refused.exception.code, 'pins_missing')
        # Without pins the server tells the app "no", so nothing waits: the refusal never says it would.
        self.assertEqual(str(refused.exception), 'Enter the certificate pins of the company network, or set "Use the normal '
                         'connection while the company network is not joined" to yes. Without pins no phone can join.')
        self.assertEqual(a.resolve({'private_network_fallback': 'no', 'private_network_pins': pin})
                         ['private_network_fallback'], 'no')
        found, bad = a.resolve_leniently({'private_network_fallback': 'no', 'latest_app_version': '1.4.0'})
        self.assertEqual((found['private_network_fallback'], found['latest_app_version']), ('yes', ''))
        self.assertEqual(bad, ['latest_app_version', 'private_network_fallback'])
        found, bad = a.resolve_leniently({'private_network_fallback': 'no', 'latest_app_version': '1.4.0',
                                          'latest_app_sha256': 'a' * 64})
        self.assertEqual((found['latest_app_version'], bad), ('1.4.0', ['private_network_fallback']))


if __name__ == '__main__':
    unittest.main()
