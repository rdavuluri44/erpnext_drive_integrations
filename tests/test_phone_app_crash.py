"""Crash reports from the phone app (P150): nothing personal is kept (not even as the record's owner), the limits
hold, a report is saved once, only app accounts may send, and a new kind of crash raises one alert, up to a cap.
Frappe is faked (its insert writes the session user as owner, as Frappe's own does); the module's code is imported
for real."""
import json
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone

fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='asha@example.com')
fake.local = types.SimpleNamespace(response={})
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
fake.ValidationError = type('ValidationError', (Exception,), {})
fake.AuthenticationError = type('AuthenticationError', (Exception,), {})
fake.PermissionError = type('PermissionError', (Exception,), {})
fake.DuplicateEntryError = type('DuplicateEntryError', (Exception,), {})
fake.UniqueValidationError = type('UniqueValidationError', (Exception,), {})


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda **_: None
fake.clear_messages = lambda: None
utils = types.ModuleType('frappe.utils')
NOW = datetime(2026, 12, 1, 12, 34, 56)
utils.now_datetime = lambda: NOW
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0: value + timedelta(hours=hours)
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'site-secret'
utils.password = password
fake.utils = utils
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.password': password, 'frappe.model': model,
                    'frappe.model.document': document})

from erpnext_drive_integrations.phone_app import api, crash, crash_rules as rules  # noqa: E402

UTC_NOW = datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc)
STACK = '\n'.join([
    'java.lang.IllegalStateException: Employee Ravi Kumar (ravi@example.com) has no site 98765 43210',
    'second.line.of.the.message mentions ravi.kumar',
    '\tat com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)',
    '\tat com.example.erp.app.TeamScreen$onClick$1.invoke(TeamScreen.kt:88)',
    '\tat androidx.compose.ComposableSingletons$TeamScreenKt$lambda-1$1.invoke(SourceFile:4)',
    'the worker said: please call me on 98765 43210',
    'Caused by: java.lang.NullPointerException: Attempt to read site of Ravi',
    'files.on.host.example.com',
    '\tat com.example.erp.app.Sites.find(Sites.kt:12)',
    '\t... 14 more',
])


def report(**changes):
    out = {'report_id': '0b7a4f8e-2c1d-4e5f-9a8b-7c6d5e4f3a2b', 'kind': 'crash', 'app_version': '0.4.1+ab12cd',
           'app_build': 41, 'android_sdk': 34, 'device': 'Samsung SM-A155F', 'occurred_at': '2026-12-01T06:15:00Z',
           'screen': 'team.mark', 'stack': STACK}
    out.update(changes)
    return out


class RulesTests(unittest.TestCase):
    def test_nothing_but_code_is_kept_from_the_stack(self):
        record = rules.check(report(), 64, UTC_NOW)
        for personal in ('Ravi', 'ravi', '98765', 'please call', 'Attempt to read', 'second.line', 'host.example'):
            self.assertNotIn(personal, record['stack'])
        self.assertIn('java.lang.IllegalStateException', record['stack'])
        self.assertIn('\tat com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)', record['stack'])
        self.assertIn('Caused by: java.lang.NullPointerException', record['stack'])
        self.assertIn('\t... 14 more', record['stack'])
        self.assertEqual(record['lines_removed'], 3)
        self.assertEqual(record['exception_class'], 'java.lang.IllegalStateException')
        self.assertEqual(record['top_frame'], 'at com.example.erp.app.TeamScreen.mark(TeamScreen.kt:120)')
        self.assertEqual(record['occurred_at'], '2026-12-01T06:00:00Z')  # rounded down to the hour

    def test_generated_names_and_shrunk_builds_are_kept(self):
        record = rules.check(report(), 64, UTC_NOW)
        self.assertIn('\tat androidx.compose.ComposableSingletons$TeamScreenKt$lambda-1$1.invoke(SourceFile:4)',
                      record['stack'])
        nested = rules.check(report(stack='java.lang.Error\n\tat a.b.C.$$Nest$mrun(Unknown Source:2)'), 64, UTC_NOW)
        self.assertIn('\tat a.b.C.$$Nest$mrun(Unknown Source:2)', nested['stack'])
        d8 = rules.check(report(stack='java.lang.Error\n\tat a.b.C.-$$Nest$mrun(SourceFile:3)'), 64, UTC_NOW)
        self.assertIn('\tat a.b.C.-$$Nest$mrun(SourceFile:3)', d8['stack'])

    def test_a_frame_location_that_is_not_a_file_name_is_replaced(self):
        for where in ('asha@example.com', 'ravikumar', 'Ravi Kumar'):
            record = rules.check(report(stack=f'java.lang.Error\n\tat a.b.C.d({where})'), 64, UTC_NOW)
            self.assertIn('\tat a.b.C.d(?)', record['stack'])
            self.assertNotIn(where, record['stack'])

    def test_a_kept_line_is_at_most_300_characters(self):
        long_class = 'a.' + 'b' * 400 + '.C'
        record = rules.check(report(stack=long_class + ': message'), 64, UTC_NOW)
        self.assertLessEqual(max(len(line) for line in record['stack'].split('\n')), rules.MAX_LINE)

    def test_native_frames_lose_the_random_install_folders(self):
        native = ('#00 pc 000000000004f3a8  /data/app/~~Q2r9xT_bA1==/com.example.erp-Zk3_p0Lw==/lib/arm64/'
                  'libface.so (detect+164) (BuildId: 1a2b)')
        record = rules.check(report(kind='native', stack=native), 64, UTC_NOW)
        self.assertEqual(record['stack'], '#00 pc /data/app/~~*/com.example.erp-*/lib/arm64/libface.so (detect)')
        other = native.replace('Q2r9xT_bA1==', 'Ww8Yy7==').replace('Zk3_p0Lw==', 'Mm1==')
        self.assertEqual(rules.check(report(kind='native', stack=other), 64, UTC_NOW)['group_key'],
                         record['group_key'])
        old = '#01 pc 0001 /data/app/com.example.erp-1/lib/arm/libface.so'
        self.assertEqual(rules.check(report(kind='native', stack=old), 64, UTC_NOW)['stack'],
                         '#01 pc /data/app/com.example.erp-*/lib/arm/libface.so')

    def test_any_other_field_is_refused(self):
        for extra in ('user', 'email', 'logcat', 'employee'):
            with self.assertRaises(rules.CrashError) as caught:
                rules.check(report(**{extra: 'x'}), 64, UTC_NOW)
            self.assertEqual(caught.exception.code, 'crash_field_not_allowed')

    def test_fields_are_checked(self):
        bad = ({'report_id': 'one'}, {'kind': 'oops'}, {'app_version': 'a b'}, {'android_sdk': '34'},
               {'android_sdk': 99}, {'device': 'Asha\'s phone'}, {'screen': 'team mark'}, {'screen': 'worker.4711'},
               {'occurred_at': 'yesterday'}, {'occurred_at': '2026-12-01T06:15:00'},
               {'occurred_at': '2026-12-02T06:15:00Z'}, {'stack': 'only words here'}, {'app_build': True},
               {'app_build': 2 ** 31}, {'stack': None})
        for change in bad:
            with self.assertRaises(rules.CrashError, msg=change) as caught:
                rules.check(report(**change), 64, UTC_NOW)
            self.assertEqual(caught.exception.code, 'crash_invalid', change)
        self.assertEqual(rules.check(report(screen='team.mark2', app_build=2 ** 31 - 1), 64, UTC_NOW)['screen'],
                         'team.mark2')

    def test_size_is_limited(self):
        with self.assertRaises(rules.CrashError) as caught:
            rules.check(report(stack=STACK + '\n' + '\tat a.b.C.d(C.kt:1)\n' * 4000), 64, UTC_NOW)
        self.assertEqual(caught.exception.code, 'crash_too_large')
        with self.assertRaises(rules.CrashError) as caught:
            rules.check(json.dumps(report(stack='x' * 70000)), 64, UTC_NOW)
        self.assertEqual(caught.exception.code, 'crash_too_large')

    def test_the_group_survives_moved_lines_and_differs_by_failure(self):
        first = rules.check(report(), 64, UTC_NOW)['group_key']
        moved = rules.check(report(stack=STACK.replace('TeamScreen.kt:120', 'TeamScreen.kt:131')), 64, UTC_NOW)
        other = rules.check(report(stack=STACK.replace('IllegalStateException', 'IllegalArgumentException')), 64,
                            UTC_NOW)
        self.assertEqual(first, moved['group_key'])
        self.assertNotEqual(first, other['group_key'])
        self.assertRegex(first, r'^[0-9a-f]{16}$')

    def test_the_fingerprint_is_of_what_is_kept_only(self):
        """A cut message cannot be guessed by trying texts against the stored fingerprint: two reports that differ
        only in what was cut have the same fingerprint."""
        one = rules.check(report(), 64, UTC_NOW)
        two = rules.check(report(stack=STACK.replace('Ravi Kumar', 'Asha Rao')), 64, UTC_NOW)
        self.assertEqual(one['content_hash'], two['content_hash'])
        later = rules.check(report(occurred_at='2026-12-01T06:01:07Z'), 64, UTC_NOW)  # the same hour
        self.assertEqual(one['content_hash'], later['content_hash'])
        self.assertEqual(one['content_hash'], rules.content_hash(one))
        self.assertNotEqual(one['content_hash'], rules.check(report(app_version='0.4.2'), 64, UTC_NOW)['content_hash'])

    def test_settings_have_defaults_and_ranges(self):
        self.assertEqual(rules.settings_from({}), {'retention_days': 30, 'max_report_kb': 64,
                                                  'reports_per_person_hour': 20, 'rising_per_hour': 20,
                                                  'new_kind_alerts_per_hour': 5})
        self.assertEqual(rules.checked_setting('retention_days', '90'), 90)
        for wrong in (6, 181, '3.5', 'ten', True, 30.5):
            with self.assertRaises(ValueError):
                rules.checked_setting('retention_days', wrong)
        self.assertEqual(rules.settings_from({'retention_days': 999})['retention_days'], 30)

    def test_the_person_is_counted_by_a_keyed_hash_only(self):
        key = rules.person_key('asha@example.com', '2026-12-01 12', 'site-secret')
        self.assertNotIn('asha', key)
        self.assertNotEqual(key, rules.person_key('ravi@example.com', '2026-12-01 12', 'site-secret'))
        self.assertNotEqual(key, rules.person_key('asha@example.com', '2026-12-01 12', 'another-site'))

    def test_alerts_name_no_person(self):
        record = rules.check(report(), 64, UTC_NOW)
        alert = rules.alert_for_group(record)
        self.assertRegex(alert['key'], r'^[a-z0-9._:-]{1,80}$')
        self.assertNotIn('Ravi', json.dumps(alert))
        self.assertEqual(rules.alert_rising(25, 20, open_it=False)['state'], 'resolved')
        self.assertEqual(rules.alert_new_kinds(9, 5)['key'], 'crashes.new_kinds')


class Site:
    """The crash records, a Redis-like cache, users, roles and employees. Its insert behaves like Frappe's
    `db_insert`: it writes the session user as owner unless the creation time is already set."""

    def __init__(self):
        self.rows, self.cache, self.inserted = {}, {}, []
        self.users = {'asha@example.com': 'System User', 'portal@example.com': 'Website User',
                      'clerk@example.com': 'System User'}
        self.roles = {'asha@example.com': ['Field Supervisor'], 'clerk@example.com': ['Employee Self Service']}
        self.employees = {'clerk@example.com'}
        self.race = False
        self.expiring = set()

    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return False
        if doctype == 'Employee':
            return filters.get('user_id') in self.employees
        return any(all(row.get(k) == v for k, v in filters.items()) for row in self.rows.values())

    def get_value(self, doctype, filters, fields, as_dict=False):
        if doctype == 'User':
            return self.users.get(filters)
        for row in self.rows.values():
            if all(row.get(k) == v for k, v in filters.items()):
                return types.SimpleNamespace(**{f: row.get(f) for f in fields})
        return None

    def get_doc(self, values):
        site = self

        class Doc(types.SimpleNamespace):
            def db_insert(self):
                if not getattr(self, 'creation', None):  # as Frappe's db_insert
                    self.creation = self.modified = NOW
                    self.owner = self.modified_by = fake.session.user
                if site.race:  # another copy was stored a moment earlier
                    site.race = False
                    site.rows[self.name] = dict(vars(self))
                    raise fake.UniqueValidationError('report_id must be unique')
                if self.name in site.rows:
                    raise fake.DuplicateEntryError(self.name)
                site.rows[self.name] = dict(vars(self))
                site.inserted.append(self.name)
        return Doc(**values)

    def make_key(self, key):
        return 'site1|' + key

    def pipeline(self):
        site, steps = self, []

        class Pipe:
            def incrby(self, key, amount):
                steps.append(('incrby', key, amount))

            def expire(self, key, seconds):
                steps.append(('expire', key, seconds))

            def execute(self):
                out = []
                for step in steps:
                    out.append(site.incrby(step[1], step[2]) if step[0] == 'incrby' else True)
                    if step[0] == 'expire':
                        site.expiring.add(step[1])
                return out
        return Pipe()

    def incrby(self, key, amount):
        self.cache[key] = int(self.cache.get(key, 0)) + amount
        return self.cache[key]

    def get(self, key):
        value = self.cache.get(key)
        return None if value is None else str(value).encode()


class ReceiveTests(unittest.TestCase):
    def setUp(self):
        self.site = site = Site()
        fake.db = types.SimpleNamespace(exists=site.exists, get_value=site.get_value, rollback=lambda: None,
                                        delete=lambda doctype, filters: setattr(self, 'deleted', (doctype, filters)))
        fake.cache = types.SimpleNamespace(make_key=site.make_key, pipeline=site.pipeline, get=site.get)
        fake.get_doc = site.get_doc
        fake.get_roles = lambda user=None: site.roles.get(user, [])
        fake.session.user = 'asha@example.com'
        fake.local.response = {}
        fake.conf = {}
        self.raised = []
        self._raise = crash.raise_alert
        crash.raise_alert = self.raised.append
        crash.datetime = types.SimpleNamespace(now=lambda tz=None: UTC_NOW)

    def tearDown(self):
        crash.raise_alert = self._raise
        crash.datetime = datetime

    def stored(self):
        return self.site.rows[report()['report_id']]

    def test_a_report_is_stored_once_without_the_sender(self):
        first = api.report_crash(report())
        self.assertEqual((first['ok'], first['repeated']), (True, False))
        stored = self.stored()
        self.assertEqual((stored['owner'], stored['modified_by']), ('Administrator', 'Administrator'))
        self.assertNotIn('asha', json.dumps(stored, default=str))
        hour = datetime(2026, 12, 1, 12, 0, 0)
        self.assertEqual((stored['received_at'], stored['creation'], stored['modified']), (hour, hour, hour))
        self.assertTrue(all('asha' not in key for key in self.site.cache))
        self.assertEqual(self.site.expiring, set(self.site.cache))  # every count expires
        again = api.report_crash(report())
        self.assertTrue(again['repeated'])
        self.assertEqual(len(self.site.rows), 1)
        self.assertEqual([a['key'] for a in self.raised], [f"crash.{first['group']}"])

    def test_the_same_id_with_other_content_is_refused(self):
        api.report_crash(report())
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(app_version='0.4.2'))
        self.assertEqual(fake.local.response['code'], 'request_id_mismatch')

    def test_two_copies_at_the_same_moment(self):
        self.site.race = True
        answer = api.report_crash(report())
        self.assertTrue(answer['repeated'])
        self.assertEqual(len(self.site.rows), 1)

    def test_the_hourly_limit_counts_every_report_also_refused_ones(self):
        for _ in range(19):
            with self.assertRaises(fake.ValidationError):
                api.report_crash(report(email='x'))
        api.report_crash(report())  # the twentieth
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(report_id='0b7a4f8e-2c1d-4e5f-9a8b-999999999999'))
        self.assertEqual(fake.local.response['code'], 'crash_rate_limited')

    def test_new_kinds_of_crash_have_a_capped_alert_count_and_a_rising_alert(self):
        fake.session.user = 'Administrator'
        for number in range(20):
            stack = f'java.lang.Error{number}\n\tat a.b.C.d(C.kt:1)'.replace('Error0', 'Error')
            api.report_crash(report(report_id=f'0b7a4f8e-2c1d-4e5f-9a8b-{number:012d}', stack=stack))
        keys = [a['key'] for a in self.raised]
        self.assertEqual(sum(1 for k in keys if k.startswith('crash.')), 5)
        self.assertEqual(keys.count('crashes.new_kinds'), 15)
        self.assertIn('crashes.rising', keys)

    def test_only_app_accounts(self):
        fake.session.user = 'Guest'
        with self.assertRaises(fake.AuthenticationError):
            api.report_crash(report())
        self.assertEqual(fake.local.response['code'], 'not_signed_in')
        fake.session.user = 'portal@example.com'
        with self.assertRaises(fake.PermissionError):
            api.report_crash(report())
        self.assertEqual(fake.local.response['code'], 'not_allowed')
        self.site.roles['nobody@example.com'] = ['Blogger']
        self.site.users['nobody@example.com'] = 'System User'
        fake.session.user = 'nobody@example.com'
        with self.assertRaises(fake.PermissionError):
            api.report_crash(report())
        self.site.users['accounts@example.com'] = 'System User'
        self.site.roles['accounts@example.com'] = ['Accounts Manager']
        fake.session.user = 'accounts@example.com'  # a Cockpit user without an employee record
        self.assertFalse(api.report_crash(report())['repeated'])
        fake.session.user = 'clerk@example.com'  # an employee without the app's roles
        self.assertTrue(api.report_crash(report())['repeated'])

    def test_switched_off(self):
        fake.conf = {'cloud_features': {'phone_app': False}}
        with self.assertRaises(fake.PermissionError):
            api.report_crash(report())
        self.assertEqual(fake.local.response['code'], 'not_available')

    def test_a_refusal_carries_its_code(self):
        with self.assertRaises(fake.ValidationError):
            api.report_crash(report(email='asha@example.com'))
        self.assertEqual(fake.local.response['code'], 'crash_field_not_allowed')
        self.assertEqual(self.site.rows, {})

    def test_clean_up_deletes_by_the_cut_off_in_one_statement(self):
        fake.db.exists = lambda doctype, filters=None: doctype == 'DocType' and filters == rules.DOCTYPE
        crash.clean_up()
        self.assertEqual(self.deleted, (rules.DOCTYPE, {'received_at': ['<', datetime(2026, 11, 1, 12, 0, 0)]}))

    def test_the_rising_alert_is_resolved_only_when_both_hours_are_quiet(self):
        crash.check_rising()
        self.assertEqual(self.raised[-1]['state'], 'resolved')
        del self.raised[:]
        self.site.cache['site1|' + rules.hour_key('all', '2026-12-01 12')] = 25  # the current hour is busy
        crash.check_rising()
        self.assertEqual(self.raised, [])
        self.site.cache.clear()
        self.site.cache['site1|' + rules.hour_key('all', '2026-12-01 11')] = 25  # the hour that just ended was busy
        crash.check_rising()
        self.assertEqual(self.raised, [])


class RecordTests(unittest.TestCase):
    def test_the_stored_fields_are_the_record_s_fields(self):
        import pathlib
        path = pathlib.Path(rules.__file__).parent / 'doctype' / 'app_crash_report' / 'app_crash_report.json'
        doctype = json.loads(path.read_text(encoding='utf-8'))
        fields = {f['fieldname'] for f in doctype['fields']}
        record = rules.check(report(), 64, UTC_NOW)
        self.assertLessEqual(set(record) | {'received_at', 'new_group'}, fields)
        self.assertFalse({'user', 'owner_email', 'employee', 'email', 'message'} & fields)
        self.assertEqual(doctype['autoname'], 'field:report_id')  # a duplicate is refused, never renamed

    def test_settings_record_matches_the_rules(self):
        import pathlib
        path = pathlib.Path(rules.__file__).parent / 'doctype' / 'app_crash_settings' / 'app_crash_settings.json'
        fields = {f['fieldname']: f for f in json.loads(path.read_text(encoding='utf-8'))['fields']}
        for spec in rules.SETTINGS:
            self.assertEqual(fields[spec['key']]['default'], str(spec['default']))
            self.assertIn(f"{spec['low']} to {spec['high']}", fields[spec['key']]['description'])


class HookTests(unittest.TestCase):
    def test_the_module_s_jobs_are_composed(self):
        from erpnext_drive_integrations import hooks
        self.assertIn('erpnext_drive_integrations.phone_app.crash.clean_up', hooks.scheduler_events['daily'])
        self.assertEqual(hooks.scheduler_events['daily'].count('erpnext_drive_integrations.phone_app.crash.clean_up'), 1)

    def test_the_clean_up_runs_while_the_feature_is_off(self):
        import importlib
        from erpnext_drive_integrations import hooks
        fake.conf = {'cloud_features': {'phone_app': False}}
        try:
            off = importlib.reload(hooks)
            self.assertIn('erpnext_drive_integrations.phone_app.crash.clean_up', off.scheduler_events['daily'])
            self.assertNotIn('erpnext_drive_integrations.phone_app.crash.check_rising',
                             off.scheduler_events.get('hourly', []))
        finally:
            fake.conf = {}
            importlib.reload(hooks)
        self.assertIn('erpnext_drive_integrations.phone_app.crash.check_rising', hooks.scheduler_events['hourly'])
        self.assertIn('erpnext_drive_integrations.phone_app.cockpit.ensure_default_cards', hooks.after_migrate)


if __name__ == '__main__':
    unittest.main()
