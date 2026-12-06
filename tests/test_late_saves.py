"""Late saves from the phone (owner, 6 December 2026: "go with recommendation 1 to 5", item 3, OUT-1 on #225).

The rule (`late_save.made_time`) runs without Frappe: the age limit at its boundary, the clock correction, a time in
the future, a missing `made_at` and bad values. Then the real request log keeps the corrected time on its row, and
the real `self_correct` call (custom_hr/api.py) accepts a late correction and refuses a too-old one, over a small fake
Frappe and the in-memory request log of tests/request_log_site.py. The team tasks' `add` and `act` are tested in
tests/test_team_tasks.py (`LateSaves`).
"""
import importlib.util
import json
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

NOW = datetime(2026, 12, 6, 12, 0, 0)


class Refused(Exception):
    pass


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe.conf, frappe._ = {}, (lambda text: text)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='person@x')
    frappe.PermissionError = frappe.ValidationError = frappe.AuthenticationError = Refused
    frappe.DoesNotExistError = frappe.TimestampMismatchError = Refused
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe.parse_json = json.loads

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.getdate = lambda v=None: NOW.date()
    utils.cint = lambda v: int(v or 0)
    utils.add_days = lambda value, days: value + timedelta(days=days)
    password = types.ModuleType('frappe.utils.password')
    password.decrypt = password.encrypt = lambda v: v
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **kw: (lambda fn: fn)
    frappe.utils, frappe.rate_limiter = utils, limiter
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.password': password,
                        'frappe.rate_limiter': limiter})
    return frappe


frappe = fake_frappe()
from erpnext_drive_integrations.custom_hr import api, app_settings, late_save, request_log, service  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402


def code(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except RuleError as error:
        return error.code
    raise AssertionError('not refused')


class TheRule(unittest.TestCase):
    """late_save.made_time: no Frappe."""

    def test_without_made_at_the_write_is_made_now(self):
        for missing in (None, '', '   '):
            self.assertIsNone(late_save.made_time(NOW, missing, 120, 7))
        self.assertIsNone(late_save.made_time(NOW, None, 'not a number', 7), 'an offset alone is not looked at')

    def test_the_age_limit_at_its_boundary(self):
        edge = NOW - timedelta(days=7)
        self.assertEqual(late_save.made_time(NOW, edge.isoformat(), 0, 7), edge, 'exactly the limit is taken')
        older = edge - timedelta(seconds=1)
        self.assertEqual(code(late_save.made_time, NOW, older.isoformat(), 0, 7), 'too_old_to_save')
        self.assertEqual(code(late_save.made_time, NOW, (NOW - timedelta(days=2)).isoformat(), 0, 1),
                         'too_old_to_save', 'the setting decides')
        self.assertEqual(late_save.TOO_OLD, 'too_old_to_save')

    def test_the_clock_difference_is_added(self):
        # The phone's clock is an hour behind the server's: offset +3600.
        made = late_save.made_time(NOW, '2026-12-06T08:00:00', 3600, 7)
        self.assertEqual(made, datetime(2026, 12, 6, 9, 0, 0))
        # Just past the limit on the phone's clock, but inside it on the server's.
        phone = (NOW - timedelta(days=7, minutes=30)).isoformat()
        self.assertEqual(late_save.made_time(NOW, phone, 3600, 7), NOW - timedelta(days=7, minutes=-30))
        self.assertEqual(code(late_save.made_time, NOW, phone, 0, 7), 'too_old_to_save')
        self.assertEqual(late_save.made_time(NOW, '2026-12-06T08:00:00', '3600', 7), datetime(2026, 12, 6, 9),
                         'an offset sent as text is read')

    def test_a_time_in_the_future_is_refused_beyond_the_tolerance(self):
        self.assertEqual(late_save.made_time(NOW, (NOW + timedelta(minutes=2)).isoformat(), 0, 7),
                         NOW + timedelta(minutes=2), 'two minutes ahead is clock drift')
        self.assertEqual(code(late_save.made_time, NOW, (NOW + timedelta(minutes=3)).isoformat(), 0, 7),
                         'time_future')
        self.assertEqual(code(late_save.made_time, NOW, NOW.isoformat(), 600, 7), 'time_future',
                         'the corrected time is judged')

    def test_bad_values_are_refused_with_their_code(self):
        for bad in ('yesterday', '2026-13-01T00:00:00', 12345, ['2026-12-06']):
            self.assertEqual(code(late_save.made_time, NOW, bad, 0, 7), 'time_invalid', bad)
        for bad in (True, 'soon', float('nan'), float('inf'), 8 * 86400, -8 * 86400, [1]):
            self.assertEqual(code(late_save.made_time, NOW, NOW.isoformat(), bad, 7), 'clock_invalid', bad)
        self.assertEqual(late_save.made_time(NOW, (NOW - timedelta(days=8)).isoformat(), 8 * 86400, 30), NOW,
                         'an offset is allowed up to the limit in force')

    def test_a_time_with_a_zone_is_put_on_the_sites_zone(self):
        utc = (NOW - timedelta(hours=5, minutes=30)).replace(tzinfo=timezone.utc)
        site_zone = timezone(timedelta(hours=5, minutes=30))  # a site's zone (by name on a site: its `time_zone`)
        self.assertEqual(late_save.made_time(NOW, utc.isoformat(), 0, 7, site_zone), NOW)
        self.assertEqual(late_save.made_time(NOW, utc.strftime('%Y-%m-%dT%H:%M:%SZ'), 0, 7, site_zone), NOW)
        self.assertEqual(late_save.made_time(NOW, '2026-12-06T12:00:00+05:30', 0, 7, site_zone), NOW)
        self.assertEqual(late_save.made_time(NOW, NOW.isoformat(), 0, 7, 'No/Such_Zone'), NOW,
                         'an unknown zone name never fails the call')

    def test_a_late_corrections_location_is_judged_at_the_time_it_was_made(self):
        made = NOW - timedelta(days=3)
        gps_phone = made - timedelta(minutes=3) - timedelta(seconds=60)  # the phone's clock is a minute behind
        self.assertEqual(late_save.capture_time(made, gps_phone, 60, timedelta(minutes=5)),
                         (made, made - timedelta(minutes=3)))
        self.assertEqual(code(late_save.capture_time, made, made - timedelta(minutes=6), 0, timedelta(minutes=5)),
                         'location_old')
        self.assertEqual(code(late_save.capture_time, made, None, 0), 'location_needed')
        self.assertEqual(late_save.capture_time(made, made, 0, lambda at: timedelta(minutes=1))[1], made,
                         'the setting in force at the time it was made')


class Site(unittest.TestCase):
    """On a site: the setting, the request log's row, and the `self_correct` call."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        frappe.local.response.clear()
        self.log = site.RealLog(frappe).start()
        self.addCleanup(self.log.stop)
        self.corrected = []

        def correct(data, made=None):
            self.corrected.append((data, made))
            return {'name': data['name'], 'state': 'Submitted', 'revision': 2, 'location_missing': False}
        patch = mock.patch.object(service, 'self_correct', correct)
        patch.start()
        self.addCleanup(patch.stop)

    def payload(self, **extra):
        return dict(name='FAE-1', remarks='the right place', request_id='late-correction-0001', latitude=1,
                    longitude=2, accuracy_m=5, **extra)

    def test_the_setting_has_a_default_and_a_range(self):
        setting = app_settings.BY_KEY['late_save_max_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.kind), (7, 1, 30, 'number'))
        self.assertTrue(setting.phone, 'the phone gets it in bootstrap')
        self.assertEqual(late_save.max_days(), 7, 'the default before anything is stored')
        with mock.patch.object(app_settings, '_stored', return_value=({'late_save_max_days': '3'}, [])):
            self.assertEqual(late_save.max_days(), 3)
        for bad in ('0', '31', 'x'):
            with self.assertRaises(app_settings.SettingError):
                app_settings.check(setting, bad)

    def test_the_row_keeps_the_phones_time_beside_its_arrival(self):
        made = NOW - timedelta(days=2)
        request_log.once('self_correct', 'late-row-000000001', lambda: {'ok': True}, made_on_phone_at=made)
        request_log.once('self_correct', 'now-row-0000000001', lambda: {'ok': True})
        (late,), (now,) = self.log.by_id('late-row-000000001'), self.log.by_id('now-row-0000000001')
        self.assertEqual(late.made_on_phone_at, made)
        self.assertNotIn('made_on_phone_at', now, 'a write sent at once has none')
        doc = json.loads((HR / 'doctype/app_request/app_request.json').read_text(encoding='utf-8'))
        field = next(f for f in doc['fields'] if f['fieldname'] == 'made_on_phone_at')
        self.assertEqual((field['fieldtype'], field.get('read_only')), ('Datetime', 1))
        self.assertIn('made_on_phone_at', doc['field_order'])

    def test_self_correct_takes_a_late_correction(self):
        made_at = (NOW - timedelta(days=3)).isoformat()
        out = api.self_correct(self.payload(made_at=made_at, clock_offset_s=30))
        self.assertEqual(out['state'], 'Submitted')
        (data, made), = self.corrected
        self.assertEqual(made, NOW - timedelta(days=3) + timedelta(seconds=30), 'the service judges the place at it')
        (row,) = self.log.by_id('late-correction-0001')
        self.assertEqual(row.made_on_phone_at, made)

    def test_self_correct_refuses_a_too_old_correction_and_keeps_nothing(self):
        made_at = (NOW - timedelta(days=8)).isoformat()
        with self.assertRaises(Refused) as refused:
            api.self_correct(self.payload(made_at=made_at))
        self.assertIn('no longer accepted', str(refused.exception))
        self.assertEqual(self.log.response.get('code'), 'too_old_to_save')
        self.assertEqual(self.corrected, [])
        self.assertEqual(self.log.by_id('late-correction-0001'), [], 'a refused save keeps its ID unused')
        with self.assertRaises(Refused):
            api.self_correct(self.payload(made_at=(NOW + timedelta(hours=1)).isoformat()))
        self.assertEqual(self.log.response.get('code'), 'time_future')

    def test_self_correct_without_made_at_is_made_now(self):
        api.self_correct(self.payload())
        (data, made), = self.corrected
        self.assertIsNone(made)
        (row,) = self.log.by_id('late-correction-0001')
        self.assertNotIn('made_on_phone_at', row)

    def test_a_resend_of_an_accepted_late_save_gets_its_first_answer_whatever_its_age(self):
        payload = self.payload(made_at=(NOW - timedelta(days=6, hours=23)).isoformat())
        first = api.self_correct(dict(payload))
        with mock.patch.object(app_settings, '_stored', return_value=({'late_save_max_days': '1'}, [])):
            again = api.self_correct(dict(payload))
        self.assertTrue(again.get('repeated'))
        self.assertEqual(again['revision'], first['revision'])
        self.assertEqual(len(self.corrected), 1)

    def test_the_service_judges_a_late_corrections_place_at_the_time_it_was_made(self):
        source = (HR / 'service.py').read_text(encoding='utf-8')
        moment = source.split('def moment(')[1].split('\ndef ')[0]
        self.assertIn('late_save.capture_time,made,gps', moment)
        correct = source.split('def self_correct(')[1].split('\ndef ')[0]
        self.assertIn('moment(data,with_gps=True,made=made)', correct)
        self.assertIn('wfh_correct(doc,data,user,site,reason,leave,made)', correct)
        self.assertIn('moment(data,with_gps=True,made=made)', source.split('def wfh_correct(')[1].split('\ndef ')[0])

    def test_decisions_take_no_late_save(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        for decision in ('verify', 'review', 'review_many', 'hr_confirm', 'team_request_decide', 'approval_decide',
                         'attendance_exception_review'):
            if f'def {decision}(' in source:
                body = source.split(f'def {decision}(')[1].split('\n@frappe.whitelist')[0]
                self.assertNotIn('late_save', body, decision)
                self.assertNotIn('made_at', body, decision)


if __name__ == '__main__':
    unittest.main()
