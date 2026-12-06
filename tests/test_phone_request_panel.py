"""The Desk's "Sent to your phone" panel (P183): its script is shipped to the Desk, reacts only to the refusal code
`sent_to_phone` with its document, polls gently and stops, offers Send again and Cancel through the three calls, closes
and reloads when done, and puts every text through __(). A source-reading test: no browser is used.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'erpnext_drive_integrations/public/custom_hr/phone-request-20261205.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/custom_hr/hooks.py').read_text(encoding='utf-8')


class Panel(unittest.TestCase):
    def test_the_script_is_included_in_the_desk(self):
        self.assertIn('/assets/erpnext_drive_integrations/custom_hr/phone-request-20261205.js?v=', HOOKS)
        self.assertLess(HOOKS.index('phone-request-20261205.js'), HOOKS.index('web_include_js'))

    def test_it_reacts_only_to_the_code_with_its_document(self):
        self.assertIn("answer.code === 'sent_to_phone'", JS)
        self.assertIn('answer.phone_request', JS)
        self.assertIn('about.doctype', JS)
        self.assertIn('about.name', JS)

    def test_it_uses_the_three_calls_and_no_others(self):
        calls = set(re.findall(r"api\('([a-z_]+)'", JS))
        self.assertEqual(calls, {'phone_request_status', 'phone_request_resend', 'phone_request_cancel'})
        self.assertIn("BASE = 'erpnext_drive_integrations.custom_hr.api.'", JS)

    def test_it_polls_gently_and_stops_when_closed_or_not_waiting(self):
        self.assertIn('POLL_MS = 5000', JS)
        self.assertIn('if (closed) return;', JS)
        self.assertIn('clearTimeout(timer)', JS)
        self.assertIn('if (waiting && !closed) timer = setTimeout(poll, POLL_MS)', JS)

    def test_done_closes_the_panel_and_reloads_the_document(self):
        self.assertIn("state === 'done'", JS)
        self.assertIn('dialog.hide()', JS)
        self.assertIn('reload_doc()', JS)

    def test_the_servers_sentence_is_shown_plainly(self):
        self.assertIn('_server_messages', JS)
        self.assertIn('note.text(sentence(xhr))', JS)

    def test_one_panel_per_document(self):
        self.assertIn('if (open[key]) return;', JS)

    def test_every_user_text_goes_through_translation(self):
        quoted = re.findall(r"'([A-Z][^']{8,})'", JS)
        for text in quoted:
            self.assertRegex(JS, r"__\('" + re.escape(text))

    def test_no_library_and_no_secret_is_added(self):
        self.assertNotRegex(JS, r'https?://')
        self.assertNotIn('import ', JS)


if __name__ == '__main__':
    unittest.main()
