"""P177: a site's boundary walked as a polygon, and the check-in fence on it (no live site needed)."""
import json
import math
import pathlib
import unittest

from erpnext_drive_integrations.custom_hr import domain, site_boundary
from erpnext_drive_integrations.custom_hr.domain import RuleError

ROOT = pathlib.Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations/custom_hr'

# A site about 400 m x 300 m near 17.4°N, walked clockwise: an L shape (one corner cut out).
L_SITE = [(17.4000, 78.4000), (17.4000, 78.4040), (17.4015, 78.4040), (17.4015, 78.4020),
          (17.4027, 78.4020), (17.4027, 78.4000)]


def walked(points, accuracy=5.0):
    return [dict(latitude=a, longitude=b, accuracy_m=accuracy) for a, b in points]


class Geometry(unittest.TestCase):
    def setUp(self):
        self.values = site_boundary.settings()

    def test_inside_outside_and_the_cut_out_corner(self):
        self.assertTrue(site_boundary.contains(L_SITE, 17.4007, 78.4010)[0])
        self.assertTrue(site_boundary.contains(L_SITE, 17.4020, 78.4010)[0])
        self.assertFalse(site_boundary.contains(L_SITE, 17.4022, 78.4030)[0], 'the cut-out corner is outside')
        self.assertFalse(site_boundary.contains(L_SITE, 17.4100, 78.4100)[0])

    def test_the_margin_takes_a_point_just_outside(self):
        just_out = (17.39985, 78.4010)  # about 17 m south of the south edge
        inside, metres = site_boundary.contains(L_SITE, *just_out, margin_m=0)
        self.assertFalse(inside)
        self.assertTrue(10 < metres < 25)
        self.assertTrue(site_boundary.contains(L_SITE, *just_out, margin_m=25)[0])

    def test_a_walked_boundary_is_accepted_with_its_area(self):
        kept, area = site_boundary.validate(walked(L_SITE), self.values)
        self.assertEqual(len(kept), 6)
        self.assertTrue(80_000 < area < 140_000, area)

    def test_closing_on_the_first_point_and_repeated_taps_are_dropped(self):
        kept, _ = site_boundary.validate(walked(L_SITE + [L_SITE[0]] + [L_SITE[0]]), self.values)
        self.assertEqual(len(kept), 6)

    def test_refusals_have_codes(self):
        cases = {
            'too_few_points': walked(L_SITE[:2]),
            'point_inaccurate': walked(L_SITE, accuracy=80),
            'boundary_crosses': walked([L_SITE[0], L_SITE[2], L_SITE[1], L_SITE[3]]),
            'area_too_small': walked([(17.4, 78.4), (17.40001, 78.4), (17.40001, 78.40001)]),
            'point_invalid': [dict(latitude=95, longitude=78.4, accuracy_m=5)] * 3,
        }
        for code, raw in cases.items():
            with self.subTest(code=code), self.assertRaises(RuleError) as caught:
                site_boundary.validate(raw, self.values)
            self.assertEqual(caught.exception.code, code)

    def test_a_drawing_over_the_corner_cap_is_refused_before_any_corner_is_read(self):
        # P298 (the review of 2ac542d9a): the cap comes first for a drawing; no corner is read.
        from unittest import mock
        over = [dict(latitude=17.4, longitude=78.4)] * (self.values['max_points'] + 1)
        with mock.patch.object(site_boundary, 'drawn_point') as read, self.assertRaises(RuleError) as caught:
            site_boundary.validate(over, self.values, drawn=True)
        self.assertEqual(caught.exception.code, 'too_many_points')
        read.assert_not_called()

    def test_settings_have_defaults_and_refuse_out_of_range(self):
        self.assertEqual(site_boundary.settings()['token_hours'], 24)
        self.assertEqual(site_boundary.settings({'margin_m': 40})['margin_m'], 40)
        self.assertEqual(site_boundary.settings()['idle_hours'], 24, 'NP-2: an idle recording ends after a day')
        self.assertEqual(site_boundary.settings()['tries_per_invitation'], 5)
        self.assertEqual(site_boundary.settings({'tries_per_invitation': 20})['tries_per_invitation'], 20)
        for bad in ({'margin_m': 500}, {'token_hours': 0}, {'token_hours': 73}, {'nope': 1}, {'idle_hours': 5},
                    {'idle_hours': 169}, {'tries_per_invitation': 0}, {'tries_per_invitation': 21},
                    {'min_area_m2': 2_000_000, 'max_area_m2': 1_000_000}):
            with self.subTest(bad=bad), self.assertRaises(RuleError):
                site_boundary.settings(bad)



class Corners(unittest.TestCase):
    """P302: a corner nobody can reach, typed as a distance and a direction from the nearest spot one can stand on."""

    def test_the_corner_lies_the_typed_distance_away_in_each_main_direction(self):
        lat, lon = 17.4, 78.4
        m_lat = 1 / (site_boundary.EARTH_M * math.pi / 180)  # degrees of latitude per metre
        m_lon = m_lat / math.cos(math.radians(lat))
        cases = {0: (lat + 30 * m_lat, lon), 90: (lat, lon + 30 * m_lon), 180: (lat - 30 * m_lat, lon),
                 270: (lat, lon - 30 * m_lon)}
        for bearing, (want_lat, want_lon) in cases.items():
            with self.subTest(bearing=bearing):
                got = site_boundary.corner(lat, lon, 30, bearing)
                self.assertAlmostEqual(got[0], want_lat, places=6)
                self.assertAlmostEqual(got[1], want_lon, places=6)
                self.assertAlmostEqual(domain.distance_metres(lat, lon, *got), 30, delta=0.05)

    def test_a_diagonal_corner_and_the_date_line(self):
        got = site_boundary.corner(17.4, 78.4, 50, 45)
        self.assertAlmostEqual(domain.distance_metres(17.4, 78.4, *got), 50, delta=0.05)
        self.assertGreater(got[0], 17.4)
        self.assertGreater(got[1], 78.4)
        self.assertTrue(-180 <= site_boundary.corner(0, 179.99999, 50, 90)[1] < -179.9)

    def test_distance_direction_and_its_source_all_or_none(self):
        self.assertIsNone(site_boundary.offset({}))
        self.assertIsNone(site_boundary.offset({'offset_m': '', 'offset_bearing': None}))
        self.assertEqual(site_boundary.offset({'offset_m': '12.345', 'offset_bearing': 359.94, 'offset_by': 'compass'}),
                         (12.35, 359.9, 'compass'))
        self.assertEqual(site_boundary.offset({'offset_m': 0.996, 'offset_bearing': 0, 'offset_by': 'hand'}), (1.0, 0.0, 'hand'),
                         'checked as kept: 0.996 is kept as 1.0')
        for raw in ({'offset_m': 10}, {'offset_bearing': 10, 'offset_by': 'compass'}, {'offset_m': 10, 'offset_bearing': 1},
                    {'offset_m': 0, 'offset_bearing': 10, 'offset_by': 'compass'},
                    {'offset_m': 0.99, 'offset_bearing': 10, 'offset_by': 'compass'},
                    {'offset_m': 10, 'offset_bearing': 359.96, 'offset_by': 'compass'},
                    {'offset_m': -5, 'offset_bearing': 10, 'offset_by': 'compass'},
                    {'offset_m': 10, 'offset_bearing': 360, 'offset_by': 'compass'},
                    {'offset_m': 10, 'offset_bearing': -1, 'offset_by': 'compass'},
                    {'offset_m': 10, 'offset_bearing': 1, 'offset_by': 'map'},
                    {'offset_m': 'x', 'offset_bearing': 1, 'offset_by': 'compass'},
                    {'offset_m': float('nan'), 'offset_bearing': 1, 'offset_by': 'compass'}):
            with self.subTest(raw=raw), self.assertRaises(RuleError) as caught:
                site_boundary.offset(raw)
            self.assertEqual(caught.exception.code, 'offset_invalid')

    def test_a_direction_picked_by_hand_is_one_of_the_eight(self):
        # #430 (the owner's agent): the phone offers north, north-east, ... west, north-west and nothing between.
        for bearing in (0, 45, 90, 135, 180, 225, 270, 315):
            self.assertEqual(site_boundary.offset({'offset_m': 10, 'offset_bearing': bearing, 'offset_by': 'hand'}),
                             (10.0, float(bearing), 'hand'))
        for bearing in (10, 44.9, 46, 359.9):
            with self.subTest(bearing=bearing), self.assertRaises(RuleError) as caught:
                site_boundary.offset({'offset_m': 10, 'offset_bearing': bearing, 'offset_by': 'hand'})
            self.assertEqual(caught.exception.code, 'offset_invalid')
        self.assertEqual(site_boundary.offset({'offset_m': 10, 'offset_bearing': 10, 'offset_by': 'compass'})[1], 10.0,
                         'any direction from the compass')

    def test_corners_stood_on_count_only_5_m_apart(self):
        a, b, c = (17.4, 78.4), (17.4, 78.401), (17.401, 78.401)
        # Tap at A, type, tap at A, type, tap at A: one corner stood on, not three.
        same = [a + (None,), a + ((20.0, 0.0, 'compass'),), a + (None,), a + ((20.0, 90.0, 'compass'),), a + (None,)]
        self.assertEqual(site_boundary.stood_corners(same), 1)
        self.assertIsNotNone(site_boundary.too_few_stood(same, 3))
        apart = [a + (None,), b + (None,), c + (None,)]
        self.assertEqual(site_boundary.stood_corners(apart), 3)
        self.assertIsNone(site_boundary.too_few_stood(apart, 3))
        near = site_boundary.corner(*a, 4.9, 90)
        self.assertEqual(site_boundary.stood_corners([a + (None,), near + (None,), b + (None,)]), 2, '4.9 m apart: once')
        far = site_boundary.corner(*a, 5.1, 90)
        self.assertEqual(site_boundary.stood_corners([a + (None,), far + (None,), b + (None,)]), 3)

    def test_the_limits_and_the_tighter_one_for_a_direction_picked_by_hand(self):
        self.assertIsNone(site_boundary.too_far((50.0, 0.0, 'compass'), 50, 15))
        self.assertIn('at most 50 m', site_boundary.too_far((50.01, 0.0, 'compass'), 50, 15))
        self.assertIsNone(site_boundary.too_far((15.0, 0.0, 'hand'), 50, 15))
        self.assertEqual(site_boundary.too_far((15.5, 0.0, 'hand'), 50, 15),
                         'Without the compass, a corner may be at most 15 m away.')
        self.assertIn('at most 10 m', site_boundary.too_far((12.0, 0.0, 'hand'), 10, 15), 'never above the main limit')

    def test_computed_corners_pass_the_same_shape_checks(self):
        # The L site's far corner typed from 20 m south of it: the same boundary as walking there.
        stood = site_boundary.corner(*L_SITE[4], 20, 180)
        corners = L_SITE[:4] + [site_boundary.corner(*stood, 20, 0)] + L_SITE[5:]
        kept, area = site_boundary.validate(walked(corners), site_boundary.settings())
        _, walked_area = site_boundary.validate(walked(L_SITE), site_boundary.settings())
        self.assertAlmostEqual(area, walked_area, delta=1)
        with self.assertRaises(RuleError) as caught:
            site_boundary.validate(walked([L_SITE[0], L_SITE[2], L_SITE[1], site_boundary.corner(*L_SITE[3], 10, 0)]),
                                   site_boundary.settings())
        self.assertEqual(caught.exception.code, 'boundary_crosses')
        self.assertEqual(str(caught.exception), 'The boundary crosses itself. Walk the edge in one direction and record it again.')
        with self.assertRaises(RuleError) as caught:
            site_boundary.validate(walked([L_SITE[0], L_SITE[2], L_SITE[1], L_SITE[3]]), site_boundary.settings(), corners=True)
        self.assertEqual(str(caught.exception), 'The corners cross over each other. Tap them in order around the site.')

class Fence(unittest.TestCase):
    """domain.validate_location keeps the point+radius rule and uses the polygon only when one is given."""

    def test_point_and_radius_is_unchanged_without_a_boundary(self):
        domain.validate_location(17.4001, 78.4001, 5, 17.4, 78.4, 100, 50)
        with self.assertRaises(RuleError) as caught:
            domain.validate_location(17.41, 78.41, 5, 17.4, 78.4, 100, 50)
        self.assertEqual(caught.exception.code, 'outside_fence')

    def test_the_boundary_replaces_the_radius_when_present(self):
        far_from_centre_inside = (17.4020, 78.4005)  # inside the L, ~230 m from the old centre point
        domain.validate_location(*far_from_centre_inside, 5, 17.4, 78.4, 100, 50, boundary=L_SITE, margin_m=25)
        with self.assertRaises(RuleError) as caught:
            domain.validate_location(17.4022, 78.4030, 5, 17.4, 78.4, 5000, 50, boundary=L_SITE, margin_m=0)
        self.assertEqual(caught.exception.code, 'outside_fence', 'a wide radius no longer lets the cut-out in')

    def test_accuracy_is_still_checked_first(self):
        with self.assertRaises(RuleError) as caught:
            domain.validate_location(17.4007, 78.4010, 200, 17.4, 78.4, 0, 50, boundary=L_SITE)
        self.assertEqual(caught.exception.code, 'location_inaccurate')

    def test_own_location_passes_the_boundary_and_keeps_no_location(self):
        self.assertEqual(domain.own_location(True, None, None, None, 17.4, 78.4, 100, 50, boundary=L_SITE)[3], True)
        self.assertFalse(domain.own_location(False, 17.4007, 78.4010, 5, 17.4, 78.4, 1, 50,
                                             boundary=L_SITE, margin_m=0)[3])


class Signature(unittest.TestCase):
    """N16: one ECDSA P-256 signature per recording, at close, by the phone key."""

    def setUp(self):
        import base64
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        self.ec, self.b64 = ec, base64
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.spki = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        self.stored = [(a, b, 5.0, f'2026-12-02T10:0{i}:00+05:30') for i, (a, b) in enumerate(L_SITE)]
        self.payload = {'user': 'eng@test', 'site': 'S1', 'session': 'abc',
                        'points': [[i, a, b, c, t] for i, (a, b, c, t) in enumerate(self.stored, start=1)],
                        'closed_at': '2026-12-02T10:10:00+05:30'}

    def sign(self, payload, raw=False):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        body = json.dumps(payload).encode()
        der = self.key.sign(site_boundary.SIGNATURE_CONTEXT + b'\n' + body, self.ec.ECDSA(hashes.SHA256()))
        if raw:
            r, s = decode_dss_signature(der)
            der = r.to_bytes(32, 'big') + s.to_bytes(32, 'big')
        enc = lambda x: self.b64.urlsafe_b64encode(x).decode().rstrip('=')
        return enc(body), enc(der)

    def test_a_good_signature_der_or_raw_verifies_and_matches(self):
        for raw in (False, True):
            signed, sig = self.sign(self.payload, raw=raw)
            got = site_boundary.verify_recording(self.spki, signed, sig)
            site_boundary.matches_signed(got, 'eng@test', 'S1', 'abc', self.stored)

    def test_a_raw_signature_whose_first_byte_is_0x30_verifies(self):
        """One raw r||s signature in 256 starts with 0x30, the byte a DER signature starts with; it was refused."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        body = json.dumps(self.payload).encode()
        for _ in range(5000):
            der = self.key.sign(site_boundary.SIGNATURE_CONTEXT + b'\n' + body, self.ec.ECDSA(hashes.SHA256()))
            r, s = decode_dss_signature(der)
            raw = r.to_bytes(32, 'big') + s.to_bytes(32, 'big')
            if raw[0] == 0x30:
                break
        else:
            self.fail('no signature starting with 0x30 in 5000 tries')
        enc = lambda x: self.b64.urlsafe_b64encode(x).decode().rstrip('=')
        got = site_boundary.verify_recording(self.spki, enc(body), enc(raw))
        site_boundary.matches_signed(got, 'eng@test', 'S1', 'abc', self.stored)

    def test_missing_wrong_key_and_tampered_are_refused(self):
        signed, sig = self.sign(self.payload)
        with self.assertRaises(RuleError) as caught:
            site_boundary.verify_recording(self.spki, signed, '')
        self.assertEqual(caught.exception.code, 'signature_needed')
        other = self.ec.generate_private_key(self.ec.SECP256R1())
        from cryptography.hazmat.primitives import serialization
        other_spki = self.b64.b64encode(other.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        for key, body in ((other_spki, signed), (self.spki, signed[:-4] + 'AAAA')):
            with self.subTest(key=key[:8]), self.assertRaises(RuleError) as caught:
                site_boundary.verify_recording(key, body, sig)
            self.assertEqual(caught.exception.code, 'signature_invalid')

    def test_a_signed_list_that_differs_from_the_stored_points_is_refused(self):
        got = site_boundary.verify_recording(self.spki, *self.sign(self.payload))
        moved = list(self.stored)
        moved[2] = (moved[2][0] + 0.001, moved[2][1], 5.0, moved[2][3])
        for args in (('eng@test', 'S1', 'abc', moved), ('someone@else', 'S1', 'abc', self.stored),
                     ('eng@test', 'S2', 'abc', self.stored), ('eng@test', 'S1', 'abc', self.stored[:-1])):
            with self.subTest(args=args[:3]), self.assertRaises(RuleError) as caught:
                site_boundary.matches_signed(got, *args)
            self.assertEqual(caught.exception.code, 'signature_mismatch')


    def test_a_typed_corner_is_signed_with_its_distance_and_direction(self):
        """P302: the signed row of a typed corner carries [..., offset_m, bearing, by]; a plain row stays five long."""
        stored = list(self.stored)
        stored[2] = stored[2] + (12.5, 225.0, 'compass')
        payload = dict(self.payload, points=[list(r) for r in self.payload['points']])
        payload['points'][2] += [12.5, 225.0, 'compass']
        got = site_boundary.verify_recording(self.spki, *self.sign(payload))
        site_boundary.matches_signed(got, 'eng@test', 'S1', 'abc', stored)
        for typed in ((12.5, 226.0, 'compass'), (13.5, 225.0, 'compass'), (12.5, 225.0, 'hand')):
            other = list(stored)
            other[2] = self.stored[2] + typed
            with self.subTest(typed=typed), self.assertRaises(RuleError) as caught:
                site_boundary.matches_signed(got, 'eng@test', 'S1', 'abc', other)
            self.assertEqual(caught.exception.code, 'signature_mismatch')
        with self.assertRaises(RuleError):  # a typed corner's signed row checked as a plain point
            site_boundary.matches_signed(got, 'eng@test', 'S1', 'abc', self.stored)
        plain = site_boundary.verify_recording(self.spki, *self.sign(self.payload))
        with self.assertRaises(RuleError):
            site_boundary.matches_signed(plain, 'eng@test', 'S1', 'abc', stored)

    def test_a_signed_list_nested_too_deep_is_refused_not_an_error(self):
        from unittest import mock
        signed, sig = self.sign(self.payload)  # really signed, so the reading is reached
        with mock.patch.object(site_boundary.json, 'loads', side_effect=RecursionError), \
                self.assertRaises(RuleError) as caught:
            site_boundary.verify_recording(self.spki, signed, sig)
        self.assertEqual(caught.exception.code, 'signature_invalid')


class DocTypes(unittest.TestCase):
    def test_the_four_doctypes_are_custom_hr_and_controlled(self):
        for slug in ('field_site_boundary', 'field_site_boundary_point', 'field_site_boundary_session',
                     'field_site_boundary_token'):
            meta = json.loads((HR / f'doctype/{slug}/{slug}.json').read_text(encoding='utf-8'))
            self.assertEqual(meta['module'], 'Custom HR')
            self.assertEqual([f['fieldname'] for f in meta['fields']], meta['field_order'])
            code = (HR / f'doctype/{slug}/{slug}.py').read_text(encoding='utf-8')
            if not meta.get('istable'):
                self.assertIn('ControlledDocument', code, 'changes only through the service')

    def test_the_token_value_is_never_stored(self):
        token = json.loads((HR / 'doctype/field_site_boundary_token/field_site_boundary_token.json')
                           .read_text(encoding='utf-8'))
        names = [f['fieldname'] for f in token['fields']]
        self.assertIn('token_hash', names)
        self.assertNotIn('token', names)
        service = (HR / 'site_boundary_service.py').read_text(encoding='utf-8')
        self.assertIn('token_hash=_hash(raw)', service)

    def test_field_site_itself_is_not_changed(self):
        meta = json.loads((HR / 'doctype/field_site/field_site.json').read_text(encoding='utf-8'))
        self.assertNotIn('boundary', json.dumps(meta))


if __name__ == '__main__':
    unittest.main()
