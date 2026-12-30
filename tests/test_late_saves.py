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


class SiteBase(unittest.TestCase):
    """A site: the real request log on its in-memory table, the correction's service stood in."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location('request_log_site', Path(__file__).with_name('request_log_site.py'))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        frappe.local.response.clear()
        self.log = site.RealLog(frappe).start()
        self.addCleanup(self.log.stop)
        self.corrected = []
        self.late_proofs = []

        def correct(data, made=None, late=None):
            self.corrected.append((data, made))
            self.late_proofs.append(late)
            return {'name': data['name'], 'state': 'Submitted', 'revision': 2, 'location_missing': False}
        patch = mock.patch.object(service, 'self_correct', correct)
        patch.start()
        self.addCleanup(patch.stop)

    def payload(self, **extra):
        return dict(name='FAE-1', remarks='the right place', request_id='late-correction-0001', latitude=1,
                    longitude=2, accuracy_m=5, **extra)



class Site(SiteBase):
    """On a site: the setting, the request log's row, and the `self_correct` call."""

    def test_the_setting_has_a_default_and_a_range(self):
        setting = app_settings.BY_KEY['late_save_max_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.kind), (5, 1, 30, 'number'))
        self.assertTrue(setting.phone, 'the phone gets it in bootstrap')
        self.assertEqual(late_save.max_days(), 5, 'the default before anything is stored')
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
        made_at = (NOW - timedelta(days=6)).isoformat()
        with self.assertRaises(Refused) as refused:
            api.self_correct(self.payload(made_at=made_at))
        self.assertEqual(str(refused.exception),
                         'Saves made on the phone more than 5 days ago are no longer accepted. Do it again now.')
        self.assertEqual(self.log.response.get('code'), 'too_old_to_save')
        self.assertEqual(self.corrected, [])
        self.assertEqual(self.log.by_id('late-correction-0001'), [], 'a refused save keeps its ID unused')
        with self.assertRaises(Refused):
            api.self_correct(self.payload(made_at=(NOW + timedelta(hours=1)).isoformat()))
        self.assertEqual(self.log.response.get('code'), 'time_future')

    def test_exactly_five_days_ago_is_taken(self):
        api.self_correct(self.payload(made_at=(NOW - timedelta(days=5)).isoformat()))
        self.assertEqual([made for _, made in self.corrected], [NOW - timedelta(days=5)])

    def test_the_shorter_limits_do_not_follow_it(self):
        """Owner, 30 December 2026: "go, keep the shorter limits". Each stays as it was, whatever this setting holds."""
        from erpnext_drive_integrations.custom_hr import closing_rules as closing
        from erpnext_drive_integrations.custom_hr import domain, face_offline, face_settings, presence_rules
        for days in ('1', '5', '30'):
            with self.subTest(days=days), \
                    mock.patch.object(app_settings, '_stored', return_value=({'late_save_max_days': days}, [])):
                self.assertEqual(late_save.max_days(), int(days))
                values = app_settings.resolve({'late_save_max_days': days})
                hours = {kind: presence_rules.window_hours(kind, values.get) for kind in presence_rules.DECISION_KINDS}
                self.assertEqual(hours, dict(attendance=24, team_marks=24, leave=24, tasks=24, machinery_hours=24,
                                             petty_cash=4, purchases=4, expenses=4, store_issues=4, payments=0))
                # An own check-in without signal: one day.
                day = NOW - timedelta(days=1)
                self.assertEqual(domain.corrected_time(NOW, True, day, 0), day)
                self.assertEqual(code(domain.corrected_time, NOW, True, day - timedelta(seconds=1), 0), 'offline_too_old')
                # Team marks: two days without a sync.
                sync = face_settings.resolve({})['days_without_sync_stop']
                self.assertEqual(sync, 2)
                face_offline.sync_fresh(NOW, NOW - timedelta(days=2), sync)
                self.assertEqual(code(face_offline.sync_fresh, NOW, NOW - timedelta(days=2, seconds=1), sync),
                                 'phone_sync_too_old')
                # A missing day: HR may enter it until the salary is done.
                known = dict(hr=True, allowed_here=True, employed=True, own=None)
                self.assertIsNone(closing.why_not(closing.judge(), paid=False, **known))
                self.assertEqual(closing.why_not(closing.judge(), paid=True, **known), 'payroll_done')

    def test_self_correct_without_made_at_is_made_now(self):
        api.self_correct(self.payload())
        (data, made), = self.corrected
        self.assertIsNone(made)
        (row,) = self.log.by_id('late-correction-0001')
        self.assertNotIn('made_on_phone_at', row)

    def test_a_resend_of_an_accepted_late_save_gets_its_first_answer_whatever_its_age(self):
        payload = self.payload(made_at=(NOW - timedelta(days=4, hours=23)).isoformat())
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
                         'attendance_exception_review', 'attendance_exception_record_day', 'attendance_day_cancel',
                         'attendance_closing_enter'):
            if f'def {decision}(' in source:
                body = source.split(f'def {decision}(')[1].split('\n@frappe.whitelist')[0]
                self.assertNotIn('late_save', body, decision)
                self.assertNotIn('made_at', body, decision)


class SendOnlyToken(SiteBase):
    """BG-S1 and BG-S6 (owner, 6 December 2026): with the phone's send-only token an offline own check-out is sent
    like the offline own check-in (an online one is refused `send_only`), and `self_correct` and `self_check_out` each
    carry the phone key's signature from when they were saved, over what is sent, its request ID and its time, with the
    call's own prefix. Without the token nothing changes, and a request ID is the same request whichever credential
    sent it (BG-S5)."""

    def setUp(self):
        super().setUp()
        from cryptography.hazmat.primitives.asymmetric import ec
        from erpnext_drive_integrations.custom_hr import send_token, signin_service
        self.send_token = send_token
        self.private = ec.generate_private_key(ec.SECP256R1())
        numbers = self.private.public_key().public_numbers()
        self.jwk = {'kty': 'EC', 'crv': 'P-256', 'x': b64(numbers.x.to_bytes(32, 'big')),
                    'y': b64(numbers.y.to_bytes(32, 'big'))}
        self.token = {'name': 'PST-1', 'user': 'person@x'}
        self.checked_out = []

        def check_out(data):
            self.checked_out.append(dict(data))
            return {'name': data['name'], 'check_out_time': str(NOW), 'checkout_method': 'Self check-out (offline)'}
        for patch in (mock.patch.object(send_token, 'current', side_effect=lambda: self.token),
                      mock.patch.object(signin_service, 'phone_public_key', side_effect=lambda user: self.jwk),
                      mock.patch.object(service, 'self_checkout', check_out)):
            patch.start()
            self.addCleanup(patch.stop)

    def sign(self, document, kind, private=None):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from erpnext_drive_integrations.custom_hr import presence_rules
        raw = json.dumps(document).encode()
        signature = (private or self.private).sign(presence_rules.message(kind, raw), ec.ECDSA(hashes.SHA256()))
        return {'late_signed': b64(raw), 'late_signature': b64(signature)}

    def check_out(self, **extra):
        return dict(dict(name='FAE-1', request_id='late-checkout-00001', offline=True, latitude=1, longitude=2,
                         accuracy_m=5, device_captured_at=(NOW - timedelta(hours=3)).isoformat(), clock_offset_s=0),
                    **extra)

    def signed_check_out(self, payload, kind='late-self-check-out', **changes):
        document = {k: v for k, v in payload.items()}
        document.update({'user': 'person@x', 'photo_sha256': None, **changes})
        return dict(payload, **self.sign(document, kind))

    def refused(self, call, payload):
        with self.assertRaises(Refused):
            call(payload)
        return self.log.response.get('code')

    def test_an_offline_check_out_is_sent_signed_and_an_online_one_is_refused(self):
        self.assertIn('erpnext_drive_integrations.custom_hr.api.self_check_out', self.send_token.CALLS)
        self.assertIn('self_check_out', self.send_token.LOGGED, 'request_status answers for it under the token')
        online = self.signed_check_out(self.check_out(offline=False))
        self.assertEqual(self.refused(api.self_check_out, online), 'send_only')
        no_flag = {k: v for k, v in self.check_out().items() if k != 'offline'}
        self.assertEqual(self.refused(api.self_check_out, self.signed_check_out(no_flag)), 'send_only')
        self.assertEqual(self.checked_out, [])
        out = api.self_check_out(self.signed_check_out(self.check_out()))
        self.assertEqual(out['checkout_method'], 'Self check-out (offline)')
        (sent,) = self.checked_out
        self.assertNotIn('late_signed', sent, 'the signature is not part of the write')
        self.assertNotIn('late_signature', sent)

    def test_a_check_out_without_a_signature_with_a_bad_one_or_a_replayed_one_is_refused(self):
        payload = self.check_out()
        self.assertEqual(self.refused(api.self_check_out, dict(payload)), 'signature_needed')
        from cryptography.hazmat.primitives.asymmetric import ec
        other = ec.generate_private_key(ec.SECP256R1())
        document = dict(payload, user='person@x', photo_sha256=None)
        for kind, private, code in (('late-self-check-out', other, 'signature_invalid'),
                                    ('check-in', None, 'signature_invalid'),
                                    ('late-self-correct', None, 'signature_invalid')):
            self.assertEqual(self.refused(api.self_check_out, dict(payload, **self.sign(document, kind, private))),
                             code, kind)
        for change in ({'request_id': 'late-checkout-00002'}, {'latitude': 9},
                       {'device_captured_at': (NOW - timedelta(hours=4)).isoformat()}, {'user': 'other@x'},
                       {'device_captured_at': None}):
            self.assertEqual(self.refused(api.self_check_out, self.signed_check_out(payload, **change)),
                             'signature_mismatch', change)
        self.assertEqual(self.checked_out, [])
        self.assertEqual(self.log.by_id('late-checkout-00001'), [])

    def correction(self, **extra):
        return self.payload(made_at=(NOW - timedelta(days=1)).isoformat(), clock_offset_s=0,
                            signed='check-in-document', signature='check-in-signature', **extra)

    def signed_correction(self, payload, kind='late-self-correct', **changes):
        document = {k: v for k, v in payload.items() if k not in ('signed', 'signature', 'photo')}
        document.update({'user': 'person@x', 'photo_sha256': None, **changes})
        return dict(payload, **self.sign(document, kind))

    def test_a_correction_is_sent_with_its_own_signature(self):
        payload = self.correction()
        self.assertEqual(self.refused(api.self_correct, dict(payload)), 'signature_needed')
        self.assertEqual(self.refused(api.self_correct, self.signed_correction(payload, kind='check-in')),
                         'signature_invalid', "a check-in's signature is no correction's")
        self.assertEqual(self.refused(api.self_correct, self.signed_correction(payload, remarks='other')),
                         'signature_mismatch')
        self.assertEqual(self.refused(api.self_correct, self.signed_correction(payload, made_at=None)),
                         'signature_mismatch')
        self.assertEqual(self.corrected, [])
        out = api.self_correct(self.signed_correction(payload))
        self.assertEqual(out['state'], 'Submitted')
        (data, made), = self.corrected
        self.assertEqual(data['signed'], 'check-in-document', "the check-in's own signature goes on, unchanged")
        self.assertNotIn('late_signed', data)

    def test_a_photo_is_signed_as_its_digest(self):
        import base64
        import hashlib
        photo_bytes = b'\x89PNG-not-really'
        photo = 'data:image/png;base64,' + base64.b64encode(photo_bytes).decode()
        payload = self.correction(photo=photo)
        signed = self.signed_correction(payload, photo_sha256=hashlib.sha256(photo_bytes).hexdigest())
        api.self_correct(signed)
        self.assertEqual(len(self.corrected), 1)
        wrong = self.signed_correction(dict(payload, request_id='late-correction-0002'),
                                       photo_sha256=hashlib.sha256(b'another').hexdigest())
        self.assertEqual(self.refused(api.self_correct, wrong), 'signature_mismatch')

    def test_the_same_request_whichever_credential_sends_it(self):
        signed = self.signed_correction(self.correction())
        first = api.self_correct(dict(signed))
        self.token = None  # unlocked: the app sends the same request with its session, without the signature
        again = api.self_correct(self.correction())
        self.assertTrue(again.get('repeated'))
        self.assertEqual(again['revision'], first['revision'])
        self.assertEqual(len(self.corrected), 1)

    def late_only(self, **extra):
        """A correction kept without signal and signed only as a late save (no check-in signature of its own)."""
        payload = self.payload(made_at=(NOW - timedelta(days=1)).isoformat(), clock_offset_s=0, offline=True,
                               cue='turn_left', cue_result='passed', **extra)
        return self.signed_correction(payload)

    def test_a_late_only_correction_is_proven_by_its_late_signature_alone(self):
        # P217 (S10), BG-S11: one fingerprint, under the send-only token.
        out = api.self_correct(self.late_only())
        self.assertEqual(out['state'], 'Submitted')
        (data, _), = self.corrected
        (late,) = self.late_proofs
        self.assertEqual((late['user'], late['request_id'], late['offline']), ('person@x', 'late-correction-0001',
                                                                              True))
        self.assertNotIn('signed', data)
        self.assertNotIn('late_signed', data, 'the signature is not part of the write')

    def test_a_late_only_correction_from_the_open_apps_session_O4(self):
        self.token = None
        api.self_correct(self.late_only())  # the session's person (person@x)
        self.assertEqual(self.late_proofs[0]['user'], 'person@x')

    def test_a_late_only_correction_that_does_not_hold_is_refused(self):
        for token in (self.token, None):
            self.token = token
            good = self.late_only()
            self.assertEqual(self.refused(api.self_correct, dict(good, latitude=9)), 'signature_mismatch')
            self.assertEqual(self.refused(api.self_correct, dict(good, late_signature=good['late_signed'])),
                             'signature_invalid')
            other = self.signed_correction({k: v for k, v in good.items() if not k.startswith('late_')},
                                           user='other@x')
            self.assertEqual(self.refused(api.self_correct, other), 'signature_mismatch')
        self.assertEqual(self.corrected, [])

    def kinds(self, *on):
        """The owner's `late_signature_kinds` (P217, S10), every other setting as it is."""
        real = app_settings.value
        patch = mock.patch.object(app_settings, 'value',
                                  side_effect=lambda key: list(on) if key == 'late_signature_kinds' else real(key))
        patch.start()
        self.addCleanup(patch.stop)

    def test_every_kind_is_on_by_default(self):
        self.assertEqual(app_settings.DEFAULTS['late_signature_kinds'], ['correction', 'check_out', 'tasks'])
        self.assertIn('late_signature_kinds', app_settings.OWNER_ONLY)
        self.assertEqual([self.send_token.late_kind(c) for c in ('self_correct', 'self_check_out', 'team_tasks.add',
                                                                  'team_tasks.act')],
                         ['correction', 'check_out', 'tasks', 'tasks'])
        with self.assertRaises(app_settings.SettingError):
            app_settings.check(app_settings.BY_KEY['late_signature_kinds'], 'correction\ncheck_in')

    def test_a_kind_the_owner_left_out_is_refused_with_the_token(self):
        self.kinds('correction', 'tasks')
        self.assertEqual(self.refused(api.self_check_out, self.signed_check_out(self.check_out())),
                         'late_signature_off')
        self.assertEqual(self.checked_out, [])
        api.self_correct(self.signed_correction(self.correction()))  # another kind still goes
        self.assertEqual(len(self.corrected), 1)

    def test_a_late_only_correction_left_out_is_refused_with_either_credential(self):
        self.kinds('check_out', 'tasks')
        for token in (self.token, None):
            self.token = token
            self.assertEqual(self.refused(api.self_correct, self.late_only()), 'late_signature_off')
        self.assertEqual(self.corrected, [])

    def test_the_open_apps_session_ignores_late_fields_even_for_a_kind_left_out_BG_S12(self):
        self.kinds('tasks')
        self.token = None
        payload = dict(self.check_out(offline=False), late_signed='left-by-the-app', late_signature='x')
        api.self_check_out(payload)
        (sent,) = self.checked_out
        self.assertNotIn('late_signed', sent)
        api.self_correct(dict(self.correction(), late_signed='left-by-the-app', late_signature='x'))
        self.assertEqual(len(self.corrected), 1)

    def test_a_replayed_late_signature_does_nothing_twice(self):
        signed = self.signed_check_out(self.check_out())
        api.self_check_out(dict(signed))
        again = api.self_check_out(dict(signed))
        self.assertTrue(again.get('repeated'))
        self.assertEqual(len(self.checked_out), 1)
        moved = dict(signed, request_id='late-checkout-00009')  # the same signature under another request ID
        self.assertEqual(self.refused(api.self_check_out, moved), 'signature_mismatch')
        late = self.late_only()
        api.self_correct(dict(late))
        self.assertTrue(api.self_correct(dict(late)).get('repeated'))
        self.assertEqual(len(self.corrected), 1)

    def test_with_its_own_signature_the_late_fields_are_ignored_without_the_token_BG_S12(self):
        self.token = None
        payload = dict(self.correction(), late_signed='not-even-base64!', late_signature='x')
        api.self_correct(payload)
        (data, _), = self.corrected
        self.assertEqual(self.late_proofs, [None], "the check-in's own signature is the proof")
        self.assertEqual(data['signed'], 'check-in-document')
        self.assertNotIn('late_signed', data)

    def test_a_late_signature_without_offline_is_no_proof(self):
        # Under the token the late signature is still checked (BG-S6), but only an offline one stands in for the
        # check-in's own signature; the correction then needs that, and the service refuses it (signature_needed).
        api.self_correct(self.signed_correction(self.payload(made_at=(NOW - timedelta(days=1)).isoformat(),
                                                             clock_offset_s=0)))
        self.assertEqual(self.late_proofs, [None])

    def test_without_the_token_nothing_changes(self):
        self.token = None
        api.self_check_out(self.check_out(offline=False))
        api.self_correct(self.payload())
        self.assertEqual((len(self.checked_out), len(self.corrected)), (1, 1))


def b64(data):
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


if __name__ == '__main__':
    unittest.main()
