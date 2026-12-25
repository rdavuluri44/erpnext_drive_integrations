"""The examples of the admin console's settings page (`setting_facts.EXAMPLES`), each against the rule it speaks of.

The numbers are read from the sentence, stored on the setting's own page, and tried on the server's own rule just inside and
just past the line. So these checks fail when a rule changes and its sentence does not, when a sentence says another number
than the rule has, or when an example has no check here. One example speaks of the phone app alone; it is held against the
app's own source, as the other tests of the app's words are.
"""
import datetime
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_console_settings as console  # noqa: E402  (its fake site; imported as a module so its tests run once, there)

fake, gates, ADMIN = console.fake, console.gates, console.ADMIN
utils = gates.utils
for _name, _value in (('add_to_date', lambda v, hours=0, **_: v + datetime.timedelta(hours=hours)), ('get_system_timezone', lambda: 'UTC'),
                      ('add_days', lambda v, days: v + datetime.timedelta(days=days))):
    if not hasattr(utils, _name):
        setattr(utils, _name, _value)
if 'frappe.utils.password' not in sys.modules:
    sys.modules['frappe.utils.password'] = types.ModuleType('frappe.utils.password')
for _name in ('encrypt', 'decrypt'):
    if not hasattr(sys.modules['frappe.utils.password'], _name):
        setattr(sys.modules['frappe.utils.password'], _name, lambda text: text)

from erpnext_drive_integrations.admin_board import setting_facts  # noqa: E402
from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    admin_phone, app_settings, checkout, domain, face_attempts, face_offline, face_service, face_settings, hr_writes, presence,
    send_token)
from erpnext_drive_integrations.notifications import rules as reminders, service as notifications  # noqa: E402
from erpnext_drive_integrations.phone_app import crash, signup, signup_rules  # noqa: E402
from erpnext_drive_integrations.portal import mobile  # noqa: E402
from erpnext_drive_integrations.private_network import phone  # noqa: E402

WORDS = {'three': 3, 'fifth': 5, 'seventh': 7}
NOON = datetime.datetime(2026, 12, 24, 12, 0)
MINUTE, HOUR, SECOND = (datetime.timedelta(**{unit: 1}) for unit in ('minutes', 'hours', 'seconds'))


class Examples(console.Console):
    """A test's name is `test_<page>_<key>`."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(fake.db, 'get_single_value', create=True, side_effect=lambda d, key: self.singles[d].get(key)),
                      mock.patch.object(fake.db, 'exists', side_effect=lambda doctype, name=None: doctype == 'DocType'),
                      mock.patch.object(presence, 'setting', side_effect=lambda key: app_settings.values()[key]),
                      mock.patch.object(fake, 'get_cached_doc', create=True, side_effect=lambda d: self.singles[d])):
            patch.start()
            self.addCleanup(patch.stop)

    def example(self, page, key, pattern):
        """The numbers of the sentence; the first one, the value it speaks of, is now what the settings page holds."""
        sentence = setting_facts.EXAMPLES[page, key]
        found = re.fullmatch(pattern, sentence)
        self.assertTrue(found, sentence)
        numbers = [WORDS.get(n) or int(n) for n in found.groups()]
        self.store(page, key, numbers[0])
        return numbers

    def store(self, page, key, value):
        self.singles[admin_phone.pages()[page][0]][key] = str(value)
        app_settings.forget_newest()

    def refused(self, error, code, call, *args, **kwargs):
        with self.assertRaises(error) as caught:
            call(*args, **kwargs)
        self.assertEqual(getattr(caught.exception, 'code', None) or fake.local.response.get('code'), code)

    def test_every_example_has_a_check_here(self):
        checks = {name[5:] for name in vars(Examples) if name.startswith('test_') and not name.startswith('test_every')}
        self.assertEqual(checks, {f'{page}_{key}' for page, key in setting_facts.EXAMPLES})

    def test_app_location_max_age_minutes(self):
        limit, too_old = self.example('app', 'location_max_age_minutes',
                                      r'With (\d+), a location taken (\d+) minutes before the check-in is refused\.')
        self.assertEqual(domain.capture_time(NOON, NOON - limit * MINUTE, freshness=app_settings.location_max_age)[0], NOON)
        for age in (limit * MINUTE + SECOND, too_old * MINUTE):
            self.refused(domain.RuleError, 'location_old', domain.capture_time, NOON, NOON - age,
                         freshness=app_settings.location_max_age)
        self.assertEqual(too_old, limit + 1, 'the first whole minute that is too old')

    def test_app_auto_check_out_hours(self):
        _hours, came, came_minute, went, went_minute = self.example('app', 'auto_check_out_hours', (
            r'With (\d+), a person who checked in at (\d\d):(\d\d) and did not check out is checked out at (\d\d):(\d\d)\.'))
        check_in, end = NOON.replace(hour=came, minute=came_minute), NOON.replace(hour=went, minute=went_minute)
        entry = gates.Bag(name='ENTRY-1', employee='EMP-1', state='Submitted', attendance_status='Present',
                          check_in_time=check_in, check_out_time=None, auto_checkout_at=checkout.due_time(check_in))
        written = []
        timeouts = types.ModuleType('rq.timeouts')
        timeouts.JobTimeoutException = type('JobTimeoutException', (Exception,), {})
        with mock.patch.dict(sys.modules, {'rq': types.ModuleType('rq'), 'rq.timeouts': timeouts}), \
                mock.patch.object(fake, 'get_all', side_effect=lambda _doctype, filters, **_: [
                    entry] if entry.auto_checkout_at <= filters['auto_checkout_at'][1] else []), \
                mock.patch.object(fake, 'get_doc', return_value=entry), mock.patch.object(fake.db, 'sql', create=True), \
                mock.patch.object(fake.db, 'set_value', side_effect=lambda _doctype, _name, values: written.append(values)):
            for now, closed in ((end - SECOND, 0), (end, 1)):
                with mock.patch.object(checkout, 'now_datetime', return_value=now):
                    self.assertEqual(checkout.close_due_entries(), closed, now)
        self.assertEqual([w['check_out_time'] for w in written], [end])

    def test_app_remind_hours(self):
        """The phone app's own words and its own use of the setting: no rule of the server is in it."""
        hours, said = self.example('app', 'remind_hours', r'With (\d+), the app offers "Remind me in (\d+) hours"\.')
        core, app = console.KOTLIN, gates.ROOT / 'mobile-native/app/src/main/kotlin/com/example/erp/app'
        alerts = (core / 'Alerts.kt').read_text(encoding='utf-8')
        label, = re.findall(r'fun remindLabel\(hours: Int = [\w.]+\): String = "([^"]*\$\{hours\(hours\)\})"', alerts)
        many, = re.findall(r'private fun hours\(n: Int\) = if \(n == 1\) "1 hour" else "([^"]*)"', alerts)
        offered = label.replace('${hours(hours)}', many.replace('$n', str(app_settings.values()['remind_hours'])))
        self.assertEqual((offered, said), (re.search('"(.*)"', setting_facts.EXAMPLES['app', 'remind_hours'])[1], hours))
        self.assertTrue(app_settings.BY_KEY['remind_hours'].phone, 'the app gets it')
        self.assertIn('Whole("remind_hours", ', (core / 'AppSettings.kt').read_text(encoding='utf-8'))
        self.assertIn('OutlineButton(Alerts.remindLabel(remindHours), onRemind)', (app / 'InboxScreen.kt').read_text(encoding='utf-8'))

    def test_app_leave_allocation_second_approver_days(self):
        limit, days = self.example('app', 'leave_allocation_second_approver_days', (
            r'With (\d+), an allocation that brings a person to (\d+) days waits for a second HR Manager\.'))
        self.assertEqual([hr_writes.needs_second(n) for n in (limit, days)], [False, True])
        self.assertEqual(days, limit + 1)

    def test_app_private_network_joins_per_day(self):
        limit, over = self.example('app', 'private_network_joins_per_day',
                                   r'With (\d+), a (\w+) join key for the same person on one day is refused\.')
        self.store('app', 'private_network', 'yes')
        counts, now, made = {}, gates.NOW[0], []
        cache = types.SimpleNamespace(make_key=str, ttl=lambda key: 1, expire=lambda key, seconds: None,
                                      incr=lambda key: counts.__setitem__(key, counts.get(key, 0) + 1) or counts[key])
        maker = types.SimpleNamespace(phone_key=lambda *a: made.append(a) or ('key', str(len(made))))
        record = types.SimpleNamespace(name='LOG-1', insert=lambda **_: None)
        with mock.patch.multiple(phone, _maker=lambda config: maker, _config=lambda log=True: {
                'phones': {'control_url': 'https://net.site.example', 'server_address': '100.64.0.1:443'}}), \
                mock.patch.multiple(send_token, in_use=lambda: False, key_mark=lambda user: 'f' * 64,
                                    _sign_in_ends_at=lambda binding: now + 24 * HOUR), \
                mock.patch.multiple(presence, request_device=lambda: 'phone', suspended=lambda user: False,
                                    require_signed_decision=lambda action, strict=False: None), \
                mock.patch.multiple(mobile, token_binding_now=lambda: {}, binding_device=lambda binding: 'phone'), \
                mock.patch.object(fake, 'cache', cache), mock.patch.object(fake, 'get_doc', return_value=record), \
                mock.patch.object(fake.db, 'set_value'):
            for _number in range(over - 1):
                self.assertTrue(phone.join()['key'])
            self.refused(fake.ValidationError, 'too_many_joins', phone.join)
            fake.session.user = console.PERSON  # another person has a count of their own
            self.assertTrue(phone.join()['key'])
        self.assertEqual((len(made), over), (limit + 1, limit + 1))

    def test_face_failed_checks_mark_by_hand(self):
        limit, opens = self.example('face', 'failed_checks_mark_by_hand',
                                    r'With (\d+), "Mark by hand" opens after (\w+) failed face checks in a row\.')
        limits = face_settings.values()

        def mark(failed, recognised=None):
            rows = [dict(attempt_id=f'attempt-{n}', kind=face_offline.FAILED_CHECK, recorded_by=console.PERSON, site='Site',
                         employee=None, at=NOON - (failed - n) * MINUTE, used_for=None) for n in range(failed)]
            with mock.patch.multiple(face_attempts, session_rows=lambda ids: rows, last_recognition=lambda *a: recognised):
                return face_service.session_check(console.PERSON, 'Site', 'EMP-1', None, NOON, limits)
        self.assertEqual(len(mark(opens)), opens)
        self.refused(fake.ValidationError, 'mark_by_hand_not_open', mark, opens - 1)
        self.refused(fake.ValidationError, 'mark_by_hand_not_open', mark, opens, NOON - opens * MINUTE)  # not in a row
        for failed, opened in ((opens, True), (opens - 1, False)):  # the same on the supervisor's screen
            seen = face_offline.standing(NOON, [], [], [NOON - (n + 1) * MINUTE for n in range(failed)], limits)
            self.assertIs(seen['mark_by_hand'], opened)
        self.assertEqual(opens, limit)

    def test_signup_check_code_tries(self):
        limit, last = self.example('signup', 'check_code_tries', r'With (\d+), the (\w+) wrong code refuses the request\.')
        request = gates.Bag(name='REQUEST-1', state=signup_rules.PENDING, expires_at=NOON + 24 * HOUR, modified=NOON,
                            check_code_digest='x')
        counts = {}
        nothing = {name: mock.DEFAULT for name in ('_current', '_not_own', 'drop_photo', 'save', 'settle')}
        with mock.patch.multiple(presence, decides=mock.DEFAULT, guard=mock.DEFAULT), \
                mock.patch.multiple(signup, require_user=lambda: ADMIN, lock=lambda name: request, now_datetime=lambda: NOON,
                                    doc_checkers=lambda doc: ([ADMIN], None), person_active=lambda doc: True,
                                    secret=lambda: 'secret', **nothing), \
                mock.patch.object(signup, 'bump', side_effect=lambda key, _seconds: counts.__setitem__(key, counts.get(key, 0) + 1)
                                  or counts[key]):
            def wrong():
                return signup.confirm_identity('REQUEST-1', '000000', signup_rules.ID_DOCUMENTS[0], 1, 'v')
            for _number in range(last - 1):
                self.refused(fake.ValidationError, 'check_code_wrong', wrong)
                self.assertEqual(request.state, signup_rules.PENDING)
            self.assertEqual((wrong()['state'], request.state), (signup_rules.REFUSED,) * 2)
        self.assertEqual(last, limit)

    def test_crash_rising_per_hour(self):
        limit, raises = self.example('crash', 'rising_per_hour',
                                     r'With (\d+), the (\d+)th crash report in an hour raises the alert\.')
        counts, alerts, hour = {}, [], [NOON]
        with mock.patch.multiple(crash, require_feature=mock.DEFAULT, require_app_user=mock.DEFAULT, count_person=mock.DEFAULT,
                                 store=mock.DEFAULT, require_user=lambda: ADMIN, _repeat=lambda record: None,
                                 hour_now=lambda: hour[0], raise_alert=lambda alert: alerts.append(alert['key'])), \
                mock.patch.object(crash.rules, 'check', side_effect=lambda *a: {'report_id': 'r', 'group_key': 'g'}), \
                mock.patch.object(crash.rules, 'alert_for_group', return_value={'key': 'crash.g'}), \
                mock.patch.object(crash, 'bump', side_effect=lambda key: counts.__setitem__(key, counts.get(key, 0) + 1)
                                  or counts[key]):
            for _number in range(raises - 1):
                crash.receive({})
            self.assertNotIn('crashes.rising', alerts)
            hour[0] += HOUR  # the count is of one hour
            crash.receive({})
            self.assertNotIn('crashes.rising', alerts)
            hour[0] -= HOUR
            crash.receive({})
            self.assertEqual(alerts.count('crashes.rising'), 1)
        self.assertEqual(raises, limit)

    def test_notifications_reminder_hours(self):
        hours, every = self.example('notifications', 'reminder_hours', (
            r'With (\d+), a person gets at most one reminder in (\d+) hours, for everything that waits for them\.'))
        timing = notifications.timing()
        self.assertEqual(timing.reminder_hours, hours)

        def due(since_last):
            return reminders.due_reminders(NOON, [dict(user=ADMIN, waiting_since=NOON - days * 24 * HOUR, last_reminder=last)
                                                  for days, last in ((1, NOON - since_last), (2, None), (3, None))], timing)
        self.assertEqual(due(every * HOUR - SECOND), {})
        self.assertEqual({user: seen['count'] for user, seen in due(every * HOUR).items()}, {ADMIN: 3}, 'one for all three')
        self.assertEqual(every, hours)


if __name__ == '__main__':
    unittest.main()
