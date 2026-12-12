"""custom-hr face attendance for field teams (P95): matching rules, consent, the engine slot and the stored records.

No live site and no face model: the rules are framework independent and run on plain vectors; the records are
checked from their definitions (templates readable by no role, no version history, permanent deletion).
"""
import ast
import json
import math
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

_frappe = sys.modules.setdefault('frappe', types.ModuleType('frappe'))
if not hasattr(_frappe, 'conf'):
    _frappe.conf = {}
from erpnext_drive_integrations.custom_hr import face, face_engine  # noqa: E402
from erpnext_drive_integrations.custom_hr.domain import RuleError  # noqa: E402


def unit(*values):
    length = math.sqrt(sum(v * v for v in values))
    return [v / length for v in values]


def near(base, wobble):
    """A vector close to `base` (another angle of the same face)."""
    return unit(*[b + w for b, w in zip(base, wobble)])


ALICE = unit(1, 0, 0, 0)
BOB = unit(0, 1, 0, 0)
CAROL = unit(0, 0, 1, 0)
ALICE_TWIN = unit(0.97, 0.24, 0, 0)  # very close to ALICE


class LiveStepReport(unittest.TestCase):
    """P125: the app's report of the live-person step, validated strictly."""

    def test_valid_reports(self):
        self.assertIsNone(face.validate_live_step(None))
        self.assertEqual(face.validate_live_step({'challenge': ['blink'], 'passed': True}), (('blink',), True))
        self.assertEqual(face.validate_live_step('{"challenge": ["turn_left", "turn_right", "blink"], "passed": false}'),
                         (('turn_left', 'turn_right', 'blink'), False))

    def test_invalid_reports_are_refused(self):
        for bad in ({'challenge': [], 'passed': True}, {'challenge': ['blink'] * 4, 'passed': True},
                    {'challenge': ['smile'], 'passed': True}, {'challenge': ['blink'], 'passed': 'true'},
                    {'challenge': ['blink'], 'passed': 1}, {'challenge': 'blink', 'passed': True},
                    {'challenge': ['blink'], 'passed': True, 'video': 'x'}, '{not json', ['blink'], {'passed': True}):
            with self.assertRaises(RuleError, msg=repr(bad)):
                face.validate_live_step(bad)

    def test_required_only_where_the_site_says(self):
        self.assertEqual(face.live_step_outcome(None, False), 0)
        self.assertEqual(face.live_step_outcome({'challenge': ['blink'], 'passed': False}, False), 0)
        self.assertEqual(face.live_step_outcome({'challenge': ['blink'], 'passed': True}, True), 1)
        with self.assertRaisesRegex(RuleError, 'asks for the live-person step'):
            face.live_step_outcome(None, True)
        with self.assertRaisesRegex(RuleError, 'not passed'):
            face.live_step_outcome({'challenge': ['blink'], 'passed': False}, True)

    def test_override_reason(self):
        self.assertIsNone(face.validate_override_reason(None))
        self.assertIsNone(face.validate_override_reason('  '))
        self.assertEqual(face.validate_override_reason('  Identical twin brother  '), 'Identical twin brother')
        for bad in ('short', 'x' * 301):
            with self.assertRaises(RuleError):
                face.validate_override_reason(bad)

    def test_new_fields_are_read_only_and_the_site_switch_is_off_by_default(self):
        def fields(name):
            return {f['fieldname']: f for f in json.loads((HR / 'doctype' / name / f'{name}.json').read_text(
                encoding='utf-8'))['fields']}
        switch = fields('field_site')['face_live_step_required']
        self.assertEqual((switch['fieldtype'], switch['default']), ('Check', '0'))
        self.assertEqual(fields('field_face_capture')['live_step_passed']['read_only'], 1)
        consent = fields('biometric_consent')
        for name in ('live_step_passed', 'look_alike_of', 'look_alike_reason', 'look_alike_override_by',
                     'look_alike_override_at'):
            self.assertEqual(consent[name]['read_only'], 1, name)

    def test_face_calls_are_rate_limited_per_person_inside_the_whitelist(self):
        # P135: the numbers are admin settings (defaults 120, 120, 40; the owner's "30" per session).
        from erpnext_drive_integrations.custom_hr import face_settings
        api = (HR / 'api.py').read_text(encoding='utf-8')
        for name, key, limit in (('face_identify', 'identify_per_hour', 120), ('face_capture', 'capture_per_hour', 120),
                                 ('face_enrol', 'enrol_per_hour', 40)):
            # P157 review: a resend that only gets its kept first answer is not counted (method and ID given).
            self.assertRegex(api, r"@frappe\.whitelist\(methods=\['POST'\]\)\n@face_settings\.limited\('" + key
                             + r"', '" + name + r"', [^\n]+\)\ndef " + name + r'\(', name)
            self.assertEqual(face_settings.DEFAULTS[key], limit)
        sync = (HR / 'face_api.py').read_text(encoding='utf-8')
        self.assertRegex(sync, r"@frappe\.whitelist\(methods=\['POST'\]\)\n@face_settings\.limited\('capture_per_hour', "
                               r"'face_sync', [^\n]+\)\ndef face_sync\(")
        limited = (HR / 'face_settings.py').read_text(encoding='utf-8')
        self.assertIn("rate_limit(limit=limit(key), seconds=60 * 60, methods=list(methods), ip_based=False,\n"
                      "                           user_based=True)", limited)
        self.assertIn("methods=('POST',)):", limited, 'POST only unless a call says otherwise')
        # P217 (S10): the capture photo is a GET, counted as a GET.
        self.assertRegex(api, r"@frappe\.whitelist\(methods=\['GET'\]\)\n@face_settings\.limited\('queue_photo_per_hour', "
                              r"methods=\('GET',\)\)\ndef face_queue_photo\(")
        self.assertIn("frappe.local.response['code'] = 'limit_reached'", limited)


class Settings(unittest.TestCase):
    def test_defaults_are_auraface_s_from_the_trial_and_overrides(self):
        rules = face.settings()
        # P135: one match line for phone and server, 0.45 (the owner, 1 December 2026).
        self.assertEqual((rules['match'], rules['live_ok'], rules['live_floor']), (0.45, 0.80, 0.30))
        self.assertEqual(face.settings({'match': 0.5, 'candidates': 2})['candidates'], 2)

    def test_refuses_unknown_and_out_of_bounds_values(self):
        for overrides in ({'unknown': 1}, {'match': 0.01}, {'match': 1.5}, {'margin': -1}, {'candidates': 9},
                          {'match': 0.3, 'floor': 0.4}, {'match': float('nan')}, {'live_ok': 1.5},
                          {'live_ok': 0.2, 'live_floor': 0.5}):
            with self.assertRaises(RuleError, msg=overrides):
                face.settings(overrides)


class Templates(unittest.TestCase):
    def test_normalise_refuses_bad_vectors(self):
        for bad in ([], [0, 0], ['x'], [float('inf'), 1], None):
            with self.assertRaises(RuleError):
                face.normalise(bad)
        with self.assertRaises(RuleError):
            face.normalise([1, 2, 3], dimension=4)
        self.assertAlmostEqual(sum(x * x for x in face.normalise([3, 4])), 1.0)

    def test_enrolment_needs_enough_angles_of_one_person(self):
        angles = [ALICE, near(ALICE, (0, .2, 0, 0)), near(ALICE, (0, 0, .2, 0))]
        self.assertEqual(len(face.validate_enrolment(angles)), 3)
        with self.assertRaises(RuleError):
            face.validate_enrolment(angles[:2])
        with self.assertRaises(RuleError):
            face.validate_enrolment([ALICE, BOB, CAROL])
        with self.assertRaises(RuleError):
            face.validate_enrolment([ALICE, ALICE, [1, 0, 0]])
        with self.assertRaises(RuleError):
            face.validate_enrolment([ALICE] * (face.MAXIMUM_ANGLES + 1))


class Identify(unittest.TestCase):
    roster = {'EMP-A': [ALICE], 'EMP-B': [BOB], 'EMP-C': [CAROL]}

    def test_confident_match(self):
        result = face.identify(near(ALICE, (0, .1, .1, 0)), self.roster)
        self.assertEqual(result['decision'], 'match')
        self.assertEqual(result['employee'], 'EMP-A')
        self.assertEqual(result['candidates'][0][0], 'EMP-A')

    def test_two_similar_workers_are_never_decided_automatically(self):
        roster = dict(self.roster, **{'EMP-T': [ALICE_TWIN]})
        result = face.identify(near(ALICE, (0, .12, 0, 0)), roster)
        self.assertEqual(result['decision'], 'uncertain')
        self.assertIsNone(result['employee'])
        self.assertEqual({c[0] for c in result['candidates'][:2]}, {'EMP-A', 'EMP-T'})

    def test_stranger_and_empty_roster(self):
        self.assertEqual(face.identify(unit(0, 0, 0, 1), self.roster)['decision'], 'none')
        self.assertEqual(face.identify(ALICE, {}), {'decision': 'none', 'employee': None, 'candidates': []})

    def test_candidates_are_limited_sorted_and_above_the_floor(self):
        rules = face.settings({'match': 0.95, 'floor': 0.2, 'candidates': 2})
        probe = unit(1, 0.9, 0.3, 0)
        result = face.identify(probe, self.roster, rules)
        self.assertEqual(result['decision'], 'uncertain')
        self.assertEqual([c[0] for c in result['candidates']], ['EMP-A', 'EMP-B'])
        self.assertTrue(all(score >= 0.2 for _, score in result['candidates']))

    def test_best_angle_counts(self):
        roster = {'EMP-A': [BOB, ALICE], 'EMP-C': [CAROL]}
        self.assertEqual(face.identify(ALICE, roster)['employee'], 'EMP-A')

    def test_templates_from_another_model_are_refused(self):
        with self.assertRaises(RuleError):
            face.identify([1, 0, 0], self.roster)


class LiveFace(unittest.TestCase):
    roster = Identify.roster
    probe = near(ALICE, (0, .1, .1, 0))

    def test_a_live_face_is_matched_and_the_score_reported(self):
        result = face.identify(self.probe, self.roster, live=0.97)
        self.assertEqual((result['decision'], result['employee'], result['live']), ('match', 'EMP-A', 0.97))

    def test_not_surely_live_waits_for_a_person(self):
        result = face.identify(self.probe, self.roster, live=0.5)
        self.assertEqual(result['decision'], 'uncertain')
        self.assertIsNone(result['employee'])
        self.assertEqual(result['candidates'][0][0], 'EMP-A', 'the person still sees who it looks like')
        self.assertEqual(result['note'], face.NOT_SURE_LIVE)

    def test_a_print_or_a_screen_offers_nobody(self):
        result = face.identify(self.probe, self.roster, live=0.05)
        self.assertEqual((result['decision'], result['candidates']), ('none', []))
        self.assertEqual(result['note'], face.PHOTO_OF_A_PHOTO)

    def test_an_engine_without_the_check_behaves_as_before(self):
        self.assertNotIn('live', face.identify(self.probe, self.roster))


class Crowd(unittest.TestCase):
    roster = Identify.roster
    probe = near(ALICE, (0, .1, .1, 0))

    def test_a_far_crowd_changes_nothing_but_is_reported(self):
        result = face.identify(self.probe, self.roster, crowd=(0.2, 7, 3336))
        self.assertEqual(result['decision'], 'match')
        self.assertEqual(result['crowd'], {'size': 3336, 'closest': 0.2, 'index': 7, 'wins': False})

    def test_a_stranger_close_to_the_worker_stops_the_automatic_match(self):
        best = face.identify(self.probe, self.roster)['candidates'][0][1]
        result = face.identify(self.probe, self.roster, crowd=(best - 0.01, 7, 3336))
        self.assertEqual(result['decision'], 'uncertain', 'within the margin, like two similar workers')
        self.assertFalse(result['crowd']['wins'])

    def test_a_stranger_on_top_would_have_been_the_wrong_person(self):
        result = face.identify(self.probe, self.roster, crowd=(0.999, 7, 3336))
        self.assertNotEqual(result['decision'], 'match')
        self.assertTrue(result['crowd']['wins'])
        self.assertTrue(face.identify(self.probe, {}, crowd=(0.5, 1, 10))['crowd']['wins'])


class OnePersonOneEmployee(unittest.TestCase):
    def test_the_same_face_under_another_employee_is_found(self):
        others = {'EMP-B': [BOB], 'EMP-A': [CAROL, ALICE]}
        self.assertEqual(face.same_face_elsewhere([near(ALICE, (0, .1, 0, 0))], others)[0], 'EMP-A')

    def test_different_people_and_other_models_pass(self):
        self.assertIsNone(face.same_face_elsewhere([ALICE], {'EMP-B': [BOB], 'EMP-C': [CAROL]}))
        self.assertIsNone(face.same_face_elsewhere([ALICE], {'EMP-X': [[1, 0, 0]], 'EMP-Y': []}))

    def test_the_fast_path_and_plain_python_agree(self):
        import builtins
        others = {'EMP-T': [ALICE_TWIN], 'EMP-A': [CAROL, ALICE], 'EMP-B': [BOB]}
        probe = [near(ALICE, (0, .1, 0, 0)), near(ALICE, (0, 0, .1, 0))]
        fast = face.same_face_elsewhere(probe, others)
        real_import = builtins.__import__

        def no_numpy(name, *args, **kwargs):
            if name == 'numpy':
                raise ImportError(name)
            return real_import(name, *args, **kwargs)
        builtins.__import__ = no_numpy
        try:
            plain = face.same_face_elsewhere(probe, others)
        finally:
            builtins.__import__ = real_import
        self.assertEqual(fast, plain)
        self.assertEqual(fast[0], 'EMP-A')

    def test_below_the_same_face_line_passes(self):
        self.assertIsNone(face.same_face_elsewhere([ALICE], {'EMP-T': [unit(0.5, 0.86, 0, 0)]}))

    def test_the_closest_of_several_is_named(self):
        others = {'EMP-T': [ALICE_TWIN], 'EMP-A': [ALICE]}
        self.assertEqual(face.same_face_elsewhere([ALICE], others), ('EMP-A', 1.0))


def _numpy():
    try:
        import numpy
        return numpy
    except ImportError:
        return None


class CrowdFile(unittest.TestCase):
    """The synthetic test crowd: only when switched on exactly, only for its own model, and the repository's file
    holds numbers of the pinned model (no pictures)."""

    def test_off_unless_exactly_true_and_only_on_the_test_deployment(self):
        import os
        from unittest import mock
        from erpnext_drive_integrations.custom_hr import face_crowd
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):
            for config in (None, {}, {'test_crowd': 'true'}, {'test_crowd': 1}):
                self.assertFalse(face_crowd.enabled(config), config)
                self.assertIsNone(face_crowd.closest([1.0, 0.0], 'm', config))
            self.assertTrue(face_crowd.enabled({'test_crowd': True}))
        # P95 follow-up: production never meets the strangers, whatever its site config says
        for tier in ('production', ''):
            with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': tier}):
                self.assertFalse(face_crowd.enabled({'test_crowd': True}), tier)

    @unittest.skipUnless(_numpy(), 'needs numpy')
    def test_closest_stranger_and_another_model_ignored(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'CLOUD_DEPLOYMENT_TIER': 'test'}):  # the crowd exists only on test
            self._closest_stranger_and_another_model_ignored()

    def _closest_stranger_and_another_model_ignored(self):
        import tempfile
        numpy = _numpy()
        from erpnext_drive_integrations.custom_hr import face_crowd
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'crowd.npz'
            numpy.savez(path, templates=numpy.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], numpy.float16),
                        model_id=numpy.array('model-x'))
            score, index, size = face_crowd.closest([0.1, 0.9, 0.1], 'model-x', {'test_crowd': True}, path)
            self.assertEqual((index, size), (1, 3))
            self.assertGreater(score, 0.9)
            self.assertIsNone(face_crowd.closest([0.1, 0.9, 0.1], 'model-y', {'test_crowd': True}, path))

    @unittest.skipUnless(_numpy(), 'needs numpy')
    def test_the_repository_crowd_fits_the_pinned_model(self):
        from erpnext_drive_integrations.custom_hr import face_crowd
        pins = json.loads((ROOT / 'deployment' / 'face-models.json').read_text(encoding='utf-8'))
        templates, model_id = face_crowd.load()
        self.assertEqual(model_id, pins['model_id'])
        self.assertEqual(templates.shape, (3336, 512))


class Service(unittest.TestCase):
    """What face_service must keep doing, read from its source (no live site here)."""
    source = (HR / 'face_service.py').read_text(encoding='utf-8')

    def test_enrolment_refuses_prints_and_a_face_already_enrolled_as_someone_else(self):
        # a failed reading (NaN) is never taken as live: `not (live >= floor)`, not `live < floor`
        self.assertIn("live is not None and not (live >= limits['live_floor'])", self.source)
        self.assertNotIn("live < limits['live_floor']", self.source)
        self.assertIn('face.same_face_elsewhere(templates, others, limits)', self.source)
        self.assertIn('enrolled_templates(str(model.model_id), exclude=worker.name)', self.source)

    def test_the_search_covers_the_project_and_hr_only_where_the_test_site_says_so(self):
        self.assertIn("filters={'site': ['in', project_sites(site)]}", self.source)
        self.assertIn("config().get('hr_may_capture') is True", self.source)
        self.assertNotIn('team(site, shift)', self.source, 'the shift muster is no longer the search')


class Consent(unittest.TestCase):
    good = {'accepted': True, 'agreement_version': '2026-11', 'language': 'Telugu', 'identity_checked': True}

    def test_accepts_a_complete_record(self):
        self.assertEqual(face.validate_consent(self.good), {'agreement_version': '2026-11', 'language': 'Telugu'})

    def test_refuses_anything_less(self):
        for change in ({'accepted': False}, {'accepted': 'yes'}, {'agreement_version': ''}, {'language': ' '},
                       {'identity_checked': False}, {'agreement_version': 'x' * 41}):
            with self.assertRaises(RuleError, msg=change):
                face.validate_consent(dict(self.good, **change))
        with self.assertRaises(RuleError):
            face.validate_consent(None)


class EngineSlot(unittest.TestCase):
    def test_off_until_a_model_is_adopted(self):
        with self.assertRaises(face_engine.EngineMissing) as raised:
            face_engine.load({})
        self.assertIn('licence', str(raised.exception))

    def test_only_this_apps_code_and_complete_engines(self):
        for path in ('os.system', 'erpnext_drive_integrations.custom_hr.face.missing',
                     'erpnext_drive_integrations.custom_hr.face.settings'):
            with self.assertRaises(face_engine.EngineMissing, msg=path):
                face_engine.load({'engine': path})


def doctype(folder):
    return json.loads((HR / 'doctype' / folder / f'{folder}.json').read_text(encoding='utf-8'))


class Records(unittest.TestCase):
    def test_templates_are_readable_by_no_role_and_keep_no_history(self):
        enrolment = doctype('field_face_enrolment')
        field = next(f for f in enrolment['fields'] if f['fieldname'] == 'templates')
        self.assertEqual(field['permlevel'], 1)
        self.assertTrue(field['hidden'] and field['read_only'] and field['report_hide'] and field['print_hide'])
        self.assertFalse(any(p.get('permlevel') for p in enrolment['permissions']), 'no role may read level 1')
        self.assertFalse(enrolment['track_changes'], 'versions would copy the templates')
        for record in (enrolment, doctype('biometric_consent')):
            self.assertFalse(any(p.get(k) for p in record['permissions'] for k in ('write', 'create', 'delete')))
            self.assertEqual(record['module'], 'Custom HR')

    def test_records_are_written_only_through_the_service(self):
        for folder in ('field_face_enrolment', 'biometric_consent'):
            source = (HR / 'doctype' / folder / f'{folder}.py').read_text(encoding='utf-8')
            self.assertIn('ControlledDocument', source)

    def test_templates_are_deleted_permanently_and_photos_not_saved(self):
        source = (HR / 'face_service.py').read_text(encoding='utf-8')
        self.assertIn('delete_permanently=True', source)
        self.assertIn('encrypt(json.dumps(templates))', source)
        self.assertNotIn('save_file', source)

    def test_leavers_and_deleted_employees_lose_their_templates(self):
        from erpnext_drive_integrations.custom_hr import hooks
        events = hooks.doc_events['Employee']
        self.assertIn('erpnext_drive_integrations.custom_hr.face_service.on_employee_update', events['on_update'])
        self.assertEqual(events['on_trash'], 'erpnext_drive_integrations.custom_hr.face_service.on_employee_trash')

    def test_face_functions_are_post_only(self):
        tree = ast.parse((HR / 'api.py').read_text(encoding='utf-8'))
        found = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in ('face_enrol', 'face_identify', 'face_withdraw'):
                found[node.name] = ast.unparse(node.decorator_list[0])
        self.assertEqual(set(found), {'face_enrol', 'face_identify', 'face_withdraw'})
        for name, decorator in found.items():
            self.assertIn("methods=['POST']", decorator, name)


if __name__ == '__main__':
    unittest.main()
