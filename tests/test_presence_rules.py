"""Device and presence security (P172): the rules without Frappe (custom_hr/presence_rules.py).

These checks fail if anything but a `phone` session could verify, approve or pay; if a misspelled or missing device
claim counted as the phone; if the grace window, a second device's idle time or hard cap, the network comparison or
the heartbeat's freshness were wrong; if a cue could be used by someone else, late, twice (no record), for another cue
or not done; or if a signature by another key, over other bytes or of another kind passed.
"""
import base64
import datetime
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.custom_hr import presence_rules as r  # noqa: E402


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def key_pair():
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.generate_private_key(ec.SECP256R1())
    numbers = private.public_key().public_numbers()
    jwk = {'kty': 'EC', 'crv': 'P-256', 'x': b64(numbers.x.to_bytes(32, 'big')), 'y': b64(numbers.y.to_bytes(32, 'big'))}
    return private, jwk


def sign(private, kind, document_bytes, raw=False):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    der = private.sign(r.message(kind, document_bytes), ec.ECDSA(hashes.SHA256()))
    if raw:
        x, y = utils.decode_dss_signature(der)
        return b64(x.to_bytes(32, 'big') + y.to_bytes(32, 'big'))
    return b64(der)


class Devices(unittest.TestCase):
    def test_only_the_four_names_are_a_device(self):
        for name in ('phone', 'tablet', 'qr', 'apple'):
            self.assertEqual(r.device_of(name), name)
        for other in (None, '', 'Phone', 'phone ', 'laptop', 1, True, ['phone'], {'phone': 1}):
            self.assertIsNone(r.device_of(other), other)

    def test_verify_approve_and_pay_only_on_the_phone(self):
        for action in (r.VERIFY, r.APPROVE, r.PAY):
            self.assertFalse(r.phone_only_refused(action, 'phone'))
            for device in ('tablet', 'qr', 'apple', None, 'laptop'):
                self.assertTrue(r.phone_only_refused(action, device), (action, device))

    def test_submit_on_any_signed_in_device(self):
        for device in ('phone', 'tablet', 'qr', 'apple', None):
            self.assertFalse(r.phone_only_refused(r.SUBMIT, device))

    def test_an_unknown_action_is_an_error_not_a_pass(self):
        with self.assertRaises(ValueError):
            r.phone_only_refused('approve ', 'qr')

    def test_second_devices(self):
        self.assertTrue(r.is_second_device('tablet') and r.is_second_device('qr'))
        self.assertFalse(r.is_second_device('phone') or r.is_second_device('apple') or r.is_second_device(None))


class Grace(unittest.TestCase):
    def test_grace_window(self):
        start = datetime.datetime(2026, 12, 2, 9, 0)
        self.assertFalse(r.grace_over(start, start + datetime.timedelta(minutes=60), 60))
        self.assertTrue(r.grace_over(start, start + datetime.timedelta(minutes=61), 60))
        self.assertFalse(r.grace_over(None, start, 60))

    def test_day_start_from_a_shift_or_the_fallback_hour(self):
        day = datetime.date(2026, 12, 2)
        self.assertEqual(r.day_start(day, None, 9), datetime.datetime(2026, 12, 2, 9, 0))
        self.assertEqual(r.day_start(day, datetime.timedelta(hours=7, minutes=30), 9),
                         datetime.datetime(2026, 12, 2, 7, 30))
        self.assertEqual(r.day_start(day, '19:00:00', 9), datetime.datetime(2026, 12, 2, 19, 0))
        self.assertEqual(r.day_start(day, datetime.time(6, 15), 9), datetime.datetime(2026, 12, 2, 6, 15))


class Absence(unittest.TestCase):
    def test_reasons(self):
        self.assertIsNone(r.absence())
        self.assertEqual(r.absence(['Absent']), r.ABSENT)
        self.assertEqual(r.absence(['On Leave']), r.ON_LEAVE)
        self.assertEqual(r.absence(on_leave=True), r.ON_LEAVE)
        self.assertEqual(r.absence(team_marked_absent=True), r.ABSENT)
        self.assertIsNone(r.absence(['Present', 'Half Day']))

    def test_work_from_home_makes_only_the_leave_not_count(self):
        self.assertIsNone(r.absence([], True, False, work_from_home=True))
        self.assertIsNone(r.absence(['On Leave'], False, False, work_from_home=True))
        self.assertEqual(r.absence(['Absent'], True, False, work_from_home=True), r.ABSENT, 'marked absent by HR')
        self.assertEqual(r.absence([], True, True, work_from_home=True), r.ABSENT, 'marked absent by the team')


class SecondDevices(unittest.TestCase):
    def test_idle_and_cap(self):
        now = 1_000_000
        self.assertIsNone(r.session_problem(now - 3600, now - 60, now, 30, 4))
        self.assertEqual(r.session_problem(now - 3600, now - 31 * 60, now, 30, 4), r.SESSION_IDLE)
        self.assertEqual(r.session_problem(now - 4 * 3600 - 1, now, now, 30, 4), r.SESSION_EXPIRED)
        self.assertIsNone(r.session_problem(now - 4 * 3600, now, now, 30, 4))

    def test_same_network(self):
        self.assertTrue(r.same_network('203.0.113.7', '203.0.113.7'))
        self.assertFalse(r.same_network('203.0.113.7', '203.0.113.8'))
        self.assertTrue(r.same_network('2001:db8:1:2::10', '2001:db8:1:2:abcd::1'))   # one /64: a hotspot
        self.assertFalse(r.same_network('2001:db8:1:2::10', '2001:db8:1:3::10'))
        self.assertTrue(r.same_network('::ffff:203.0.113.7', '203.0.113.7'))
        self.assertFalse(r.same_network('203.0.113.7', '2001:db8::1'))
        for bad in ('', None, 'nonsense', '203.0.113'):
            self.assertFalse(r.same_network(bad, '203.0.113.7'))
            self.assertFalse(r.same_network('203.0.113.7', bad))

    def test_heartbeat_counts_for_two_beats(self):
        self.assertTrue(r.heartbeat_fresh(1000, 1000 + 30 * 60, 15))
        self.assertFalse(r.heartbeat_fresh(1000, 1000 + 30 * 60 + 1, 15))
        self.assertFalse(r.heartbeat_fresh(None, 1000, 15))

    def test_network_text(self):
        self.assertEqual(r.network_text(' wifi-abc '), 'wifi-abc')
        for bad in ('', None, 'x' * 201, 'a\nb'):
            with self.assertRaises(r.RuleError):
                r.network_text(bad)


class Cue(unittest.TestCase):
    issued = {'user': 'u@x', 'cue': 'blink', 'at': 1000}

    def test_a_good_cue(self):
        self.assertIsNone(r.cue_problem(self.issued, 'u@x', 'blink', 'passed', 1020, 30))

    def test_refusals(self):
        self.assertEqual(r.cue_problem(None, 'u@x', 'blink', 'passed', 1020, 30)[1], 'cue_invalid')  # unknown or used
        self.assertEqual(r.cue_problem(self.issued, 'v@x', 'blink', 'passed', 1020, 30)[1], 'cue_invalid')
        self.assertEqual(r.cue_problem(self.issued, 'u@x', 'blink', 'passed', 1031, 30)[1], 'cue_expired')
        self.assertEqual(r.cue_problem(self.issued, 'u@x', 'turn_left', 'passed', 1020, 30)[1], 'cue_invalid')
        self.assertEqual(r.cue_problem(self.issued, 'u@x', 'blink', 'failed', 1020, 30)[1], 'cue_failed')
        self.assertEqual(r.cue_problem(self.issued, 'u@x', 'blink', None, 1020, 30)[1], 'cue_failed')

    def test_new_cues_are_random_and_known(self):
        seen = {r.new_cue()[1] for _ in range(200)}
        self.assertTrue(seen <= set(r.CUES) and len(seen) > 1)
        self.assertNotEqual(r.new_cue()[0], r.new_cue()[0])

    def test_offline_cue(self):
        self.assertEqual(r.offline_cue('turn_right', 'passed'), ('turn_right', 'passed'))
        for cue, result in (('nod', 'passed'), ('blink', 'maybe'), (None, None)):
            with self.assertRaises(r.RuleError):
                r.offline_cue(cue, result)


class Signature(unittest.TestCase):
    def setUp(self):
        self.private, self.jwk = key_pair()
        self.document = json.dumps({'user': 'u@x', 'at': 1000, 'network': 'n'}).encode()

    def test_the_keys_signature_passes_in_both_forms(self):
        for raw in (False, True):
            signature = sign(self.private, r.HEARTBEAT, self.document, raw)
            self.assertTrue(r.verify_signature(self.jwk, r.HEARTBEAT, self.document, signature))

    def test_another_key_other_bytes_or_another_kind_fail(self):
        signature = sign(self.private, r.HEARTBEAT, self.document)
        _, other = key_pair()
        self.assertFalse(r.verify_signature(other, r.HEARTBEAT, self.document, signature))
        self.assertFalse(r.verify_signature(self.jwk, r.HEARTBEAT, self.document + b' ', signature))
        self.assertFalse(r.verify_signature(self.jwk, r.CHECK_IN, self.document, signature))  # a heartbeat is no check-in

    def test_a_bad_key_or_signature_is_refused(self):
        with self.assertRaises(r.RuleError):
            r.verify_signature({'kty': 'RSA'}, r.HEARTBEAT, self.document, 'AA')
        with self.assertRaises(r.RuleError):
            r.verify_signature(dict(self.jwk, x='AA'), r.HEARTBEAT, self.document, 'AA')
        with self.assertRaises(r.RuleError):
            r.verify_signature(self.jwk, r.HEARTBEAT, self.document, '')
        self.assertFalse(r.verify_signature(self.jwk, r.HEARTBEAT, self.document, b64(b'not a signature')))

    def test_signed_document(self):
        raw, data = r.signed_document(b64(self.document))
        self.assertEqual((raw, data['user']), (self.document, 'u@x'))
        for bad in (b64(b'[1,2]'), b64(b'not json'), b64(b'\xff\xfe'), '', None):
            with self.assertRaises(r.RuleError):
                r.signed_document(bad)

    def test_check_in_fields_must_match_what_was_signed(self):
        signed = {'user': 'u@x', 'site': 'S', 'request_id': 'r' * 20, 'latitude': 12.5, 'longitude': 77.25,
                  'accuracy_m': 10, 'photo_sha256': 'ab', 'cue_id': 'c', 'cue': 'blink', 'cue_result': 'passed'}
        sent = dict(signed, latitude='12.50', no_location=0, offline=False)
        self.assertIsNone(r.check_in_mismatch(signed, sent))
        self.assertEqual(r.check_in_mismatch(signed, dict(sent, latitude=12.6)), 'latitude')
        self.assertEqual(r.check_in_mismatch(signed, dict(sent, photo_sha256='cd')), 'photo_sha256')
        self.assertEqual(r.check_in_mismatch(signed, dict(sent, offline=True)), 'offline')
        self.assertEqual(r.check_in_mismatch(signed, dict(sent, user='v@x')), 'user')

    def test_photo_digest(self):
        self.assertEqual(len(r.photo_digest(b'jpeg')), 64)


class TheReasonOfADecision(unittest.TestCase):
    def test_five_characters_a_person_can_see(self):
        self.assertFalse(r.reason_problem('acted on leave'))
        self.assertFalse(r.reason_problem('  12345  '))
        self.assertTrue(r.reason_problem('no'))
        self.assertTrue(r.reason_problem(''))
        self.assertTrue(r.reason_problem(None))
        self.assertTrue(r.reason_problem('a b c'))            # three letters
        self.assertTrue(r.reason_problem('​' * 5))       # five zero-width spaces (N19)
        self.assertTrue(r.reason_problem('​ ⁠﻿‍ ok'))
        self.assertTrue(r.reason_problem('x' * 1001))
        self.assertFalse(r.reason_problem('x' * 1000))

    def test_other_scripts_count_with_their_marks_and_joiners(self):
        self.assertFalse(r.reason_problem('సెలవు'))          # Telugu: letters and vowel signs
        self.assertFalse(r.reason_problem('क्‍ष ठीक'))  # Devanagari with a joiner


if __name__ == '__main__':
    unittest.main()
