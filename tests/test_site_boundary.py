"""P177: a site's boundary walked as a polygon, and the check-in fence on it (no live site needed)."""
import json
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

    def test_settings_have_defaults_and_refuse_out_of_range(self):
        self.assertEqual(site_boundary.settings()['token_hours'], 24)
        self.assertEqual(site_boundary.settings({'margin_m': 40})['margin_m'], 40)
        for bad in ({'margin_m': 500}, {'token_hours': 0}, {'token_hours': 73}, {'nope': 1},
                    {'min_area_m2': 2_000_000, 'max_area_m2': 1_000_000}):
            with self.subTest(bad=bad), self.assertRaises(RuleError):
                site_boundary.settings(bad)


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
