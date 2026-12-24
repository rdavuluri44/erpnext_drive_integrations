"""What the app's attendance and face screens need from the server (P122; owner, 30 November 2026, on the developer's
request; and 1 December 2026): Approve or a final Reject, no Return and no reason needed (P156), the engineer's check
as a site setting (off by default), a
final rejection of an own check-in, the team's shift and the face switch per site in `bootstrap`, how a team
capture's worker was chosen, the confirmation of a second face registration, and the agreement from the server.

The rules run for real (domain.py and face.py have no Frappe); what the service does with them is read from its
source, as the other custom-hr tests do. They run for real on the test site in `custom_hr/integration_tests.py`.
"""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'

from erpnext_drive_integrations.custom_hr import domain, face  # noqa: E402


def code_of(call):
    try:
        call()
    except domain.RuleError as error:
        return error.code
    return None


def fields(doctype):
    data = json.loads((HR / 'doctype' / doctype / f'{doctype}.json').read_text(encoding='utf-8'))
    return {f['fieldname']: f for f in data['fields']}, data.get('field_order', [])


def body(path, name):
    source = path.read_text(encoding='utf-8')
    node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(source, node)


SERVICE, API, FACE, QUEUE = HR / 'service.py', HR / 'api.py', HR / 'face_service.py', HR / 'face_queue.py'


class Decision(unittest.TestCase):
    def test_approve_and_reject_only_return_is_refused_everywhere(self):
        for decision in ('Approve', 'Reject'):
            self.assertEqual(domain.review_decision(decision), decision)
        self.assertEqual(domain.REVIEW_DECISIONS, ('Approve', 'Reject'))
        self.assertEqual(code_of(lambda: domain.review_decision('Return')), 'return_off', 'the code older apps know')
        self.assertEqual(code_of(lambda: domain.review_decision('Verify')), 'decision_unknown')

    def test_the_engineer_check_is_off_by_default_and_the_return_setting_is_gone(self):
        site, order = fields('field_site')
        self.assertEqual((site['engineer_verification']['fieldtype'], site['engineer_verification']['default']),
                         ('Check', '0'))
        self.assertIn('engineer_verification', order)
        # Opus review of #362: the site is written in admin_phone.write_site, each switch only when sent.
        self.assertIn("if 'engineer_verification' in p:", (API.parent / 'admin_phone.py').read_text(encoding='utf-8'), 'saved only when sent')
        self.assertNotIn('return_for_correction', site)
        self.assertNotIn('return_for_correction', order)
        for path in (API, SERVICE):
            self.assertNotIn('return_for_correction', path.read_text(encoding='utf-8'), path.name)
        self.assertNotIn('def return_allowed', SERVICE.read_text(encoding='utf-8'))

    def test_a_rejection_is_a_state_of_its_own_with_a_notice_and_no_reason_needed(self):
        entry, _ = fields('field_attendance_entry')
        self.assertIn('Rejected', entry['state']['options'].split('\n'))
        self.assertIn('Returned', entry['state']['options'].split('\n'), 'entries returned before stay readable')
        review = body(SERVICE, 'review_entry')
        self.assertIn('fail_rule(domain.review_decision,decision)', review)
        self.assertLess(review.index('domain.review_decision'), review.index('hr_attendance(doc)'))
        self.assertIn("else:doc.state='Rejected'", review)
        self.assertNotIn("'Returned'", review)
        self.assertIn("'Attendance rejected: the day is not counted'", review)
        self.assertIn("notify(doc.captured_by,", review)
        self.assertNotIn("decision == 'Reject'", body(SERVICE, 'review_remarks'))
        self.assertIn('review_entry(name,chosen,remarks,revision,batch=True,cause=cause,site=site)', body(SERVICE, 'review_many'), 'one rule for both')

    def test_a_rejected_entry_is_never_recorded_again(self):
        capture = body(SERVICE, 'capture')
        self.assertIn("'Approved','Rejected'", capture)
        self.assertIn("'rejected_final'", capture)

    def test_the_answer_says_which_decisions_the_reviewer_has(self):
        entry = body(API, 'entry')
        self.assertIn("result['can_reject'] = result['can_review']", entry)
        self.assertIn("result['can_return'] = False", entry)


class OwnCheckIn(unittest.TestCase):
    def test_a_rejected_own_check_in_can_no_longer_be_corrected_a_returned_one_still_can(self):
        self.assertEqual(code_of(lambda: domain.may_correct('Self', 'a@x', 'a@x', 'Rejected', 'fixed')), 'rejected_final')
        self.assertIsNone(code_of(lambda: domain.may_correct('Self', 'a@x', 'a@x', 'Returned', 'fixed')))


class EngineerCheck(unittest.TestCase):
    def test_off_a_sent_entry_goes_straight_to_the_project_manager(self):
        self.assertFalse(domain.verification_needed(False, False, 'engineer@x'))
        self.assertTrue(domain.verification_needed(True, False, 'engineer@x'))
        self.assertFalse(domain.verification_needed(True, False, None), 'no engineer assigned: nothing to wait for')
        self.assertTrue(domain.verification_needed(False, True, None), "an engineer's own capture, as before")

    def test_capture_and_submission_read_the_site_setting(self):
        self.assertIn("domain.verification_needed(site.get('engineer_verification')", body(SERVICE, 'capture'))
        submit = body(SERVICE, 'submit_entry')
        self.assertIn("frappe.db.get_value('Field Site', doc.site, 'engineer_verification')", submit)
        self.assertIn('domain.verification_needed(check_on, engineer_capture', submit)


class Bootstrap(unittest.TestCase):
    def test_every_site_carries_the_shift_now_and_the_face_switch(self):
        boot = body(API, 'bootstrap')
        sites = boot.split('sites.append(')[1].split('check_in_sites=[]')[0]
        # P134: None for a site without a usable shift, so one site never fails the whole bootstrap.
        self.assertIn('shift_now=service.current_shift(doc)', sites)
        self.assertIn('face_on=face_on', sites)
        self.assertIn('face_on=True', boot)  # always on (owner, 1 December 2026, after the legal opinion)


class ChosenBy(unittest.TestCase):
    def test_how_the_worker_was_chosen_and_the_score(self):
        self.assertEqual(domain.face_choice(None, None), (None, None), 'an older app sends neither')
        self.assertEqual(domain.face_choice('matched', 0.71234), ('matched', 0.7123))
        self.assertEqual(domain.face_choice('picked', '0.5'), ('picked', 0.5))
        self.assertEqual(domain.face_choice('by_hand', None), ('by_hand', None))
        for chosen, score in (('guessed', None), (None, 0.5)):
            self.assertEqual(code_of(lambda: domain.face_choice(chosen, score)), 'face_choice_invalid')
        for score in (True, 'x', float('nan'), 1.5, -2):
            self.assertEqual(code_of(lambda: domain.face_choice('matched', score)), 'face_score_invalid', score)

    def test_stored_read_only_and_shown_to_the_project_manager(self):
        entry, order = fields('field_attendance_entry')
        self.assertEqual(entry['face_chosen_by']['options'], '\nmatched\npicked\nby_hand')
        for name in ('face_chosen_by', 'face_score', 'face_registration_unconfirmed'):
            self.assertEqual(entry[name]['read_only'], 1, name)
            self.assertIn(name, order)
            self.assertIn(f"'{name}'", body(API, 'entry'), name)
            self.assertIn(f"'{name}'", body(API, 'approvals'), name)
        capture = body(SERVICE, 'capture')
        self.assertIn("fail_rule(domain.face_choice,data.get('chosen_by'),data.get('score'))", capture)
        self.assertIn('doc.face_chosen_by=chosen_by;doc.face_score=score', capture)

    def test_the_queue_says_matched_picked_or_by_hand(self):
        record = body(QUEUE, '_record')
        self.assertIn("data['chosen_by'], data['score'] = choice or _choice(doc, employee, matched)", record)
        self.assertIn('_record(doc, matched, matched=True)', body(QUEUE, 'add'))


class SecondRegistration(unittest.TestCase):
    def test_which_enrolment_is_a_second_one(self):
        self.assertFalse(face.second_registration(None, 'm', False), 'a first enrolment')
        self.assertTrue(face.second_registration('m', 'm', False), 'already enrolled with this model')
        self.assertFalse(face.second_registration('old', 'm', False), 'to enrol again after a model change')
        self.assertTrue(face.second_registration(None, 'm', True), 'the look-alike override')

    def test_confirm_or_reject_with_a_reason(self):
        self.assertEqual(face.validate_confirmation('Confirm', None), ('Confirm', ''))
        self.assertEqual(face.validate_confirmation('Reject', ' Not the same person '), ('Reject', 'Not the same person'))
        for decision, reason in (('Reject', ''), ('Maybe', 'x'), ('Confirm', 'x' * 501)):
            with self.assertRaises(domain.RuleError):
                face.validate_confirmation(decision, reason)

    def test_unconfirmed_templates_are_kept_apart_and_never_matched(self):
        enrolment, order = fields('field_face_enrolment')
        pending = enrolment['pending_templates']
        self.assertEqual(pending['permlevel'], 1)
        self.assertTrue(pending['hidden'] and pending['read_only'] and pending['report_hide'] and pending['print_hide'])
        for name in ('awaiting_confirmation', 'pending_model_id', 'pending_angle_count', 'pending_enrolled_by',
                     'pending_enrolled_at', 'confirmed_by', 'confirmed_at', 'confirmation_remarks'):
            self.assertEqual(enrolment[name]['read_only'], 1, name)
            self.assertIn(name, order)
        enrol = body(FACE, 'enrol')
        self.assertIn("pending_templates=encrypt(json.dumps(templates))", enrol)
        self.assertLess(enrol.index('if second:'), enrol.index("templates=encrypt(json.dumps(templates)), **afresh(),"))
        self.assertNotIn('pending_templates', body(FACE, 'templates_of'), 'matching reads only confirmed templates')
        self.assertIn('if not row.templates:', body(FACE, 'templates_of'))

    def test_only_the_project_manager_other_than_the_registrar_confirms(self):
        # Owner, 1 December 2026 ("4=ok"): an HR manager no longer confirms second registrations or look-alikes.
        rule = body(FACE, 'may_confirm')
        self.assertIn('user in (enrolled_by, requested_by)', rule)  # P135: nor the one who asked
        self.assertIn('teams.is_project_manager(site, user)', rule)  # P159: the member, never the admin
        self.assertNotIn('CONFIRMER_ROLE', rule)
        confirm = body(FACE, 'confirm_registration')
        self.assertLess(confirm.index('may_confirm('), confirm.index("'worker_has_no_site'"),
                        'the permission first (the coordinator, 1 December 2026)')
        self.assertIn('templates=doc.pending_templates', confirm)

    def test_that_days_attendance_goes_to_the_project_manager_marked(self):
        self.assertIn('doc.face_registration_unconfirmed=cint(face_registration_unconfirmed(employee))', body(SERVICE, 'capture'))
        skip = body(SERVICE, 'approve_without_review')
        self.assertLess(skip.index("doc.get('face_registration_unconfirmed')"), skip.index('hr_attendance(doc)'))

    def test_endpoints(self):
        api = API.read_text(encoding='utf-8')
        self.assertRegex(api, r"@frappe\.whitelist\(methods=\['GET'\]\)\ndef face_registrations_pending\(site=None\):")
        self.assertRegex(api, r"@frappe\.whitelist\(methods=\['POST'\]\)\ndef face_registration_decide\(employee,decision,reason=None,version=None,request_id=None\):")


class Agreement(unittest.TestCase):
    def test_the_version_and_texts_come_from_the_site_config(self):
        self.assertEqual(face.agreement(None), {'version': face.AGREEMENT_VERSION, 'default_language': 'English',
                                                'languages': [], 'texts': {}})
        answer = face.agreement({'version': '2027-01', 'texts': {'English': 'Text', 'Hindi': 'Paath', '': 'x',
                                                                  'Telugu': '  ', 'Bad': 3}})
        self.assertEqual(answer['version'], '2027-01')
        self.assertEqual(answer['languages'], ['English', 'Hindi'])
        self.assertEqual(face.agreement({'version': 'x' * 41})['version'], face.AGREEMENT_VERSION)
        self.assertEqual(face.agreement({'texts': 'nope'})['texts'], {})

    def test_the_draft_version_is_the_one_in_the_sop_and_the_trial_page(self):
        sop = (ROOT / 'docs/sop/face-attendance-agreement.md').read_text(encoding='utf-8')
        self.assertIn(f'**Version:** {face.AGREEMENT_VERSION}', sop)
        trial = (ROOT / 'erpnext_drive_integrations/public/custom_hr/face_trial.js').read_text(encoding='utf-8')
        self.assertIn(f"const AGREEMENT = '{face.AGREEMENT_VERSION}'", trial)

    def test_a_signed_in_read(self):
        self.assertRegex(API.read_text(encoding='utf-8'), r"@frappe\.whitelist\(methods=\['GET'\]\)\ndef face_agreement\(\):")
        self.assertIn('require_user()', body(FACE, 'agreement'))


if __name__ == '__main__':
    unittest.main()
