"""P180: mail, chat, approvals and tasks on the Desk's top bar."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
CHAT = (ROOT / 'integrations/chat/web-module/index.js').read_text(encoding='utf-8')
SERVER = (ROOT / 'erpnext_drive_integrations/portal/desk.py').read_text(encoding='utf-8')


class StatusIcons(unittest.TestCase):
    def test_four_icons_in_the_top_bar(self):
        for key in ('mail', 'chat', 'approvals', 'tasks'):
            self.assertEqual(DESK.count('data-status="%s"' % key), 1)

    def test_the_four_stand_at_the_left_instead_of_the_coloured_mail_and_chat(self):
        self.assertLess(DESK.index('id="ph-status"'), DESK.index('id="ph-apps"'))
        self.assertIn("{% for app in portal_apps if app.id not in ('mail', 'chat') %}", DESK)
        self.assertIn('wake(id);markStatus(id);', DESK)

    def test_applications_have_plain_outlines(self):
        for name in ('erpnext', 'hrms', 'india_compliance', 'insights', 'frappe', 'drive', 'dms', 'cameras'):
            self.assertIn('\n %s:[[' % name, DESK)

    def test_a_hidden_mail_page_is_still_never_signed_in(self):
        self.assertIn("?.hidden){mailAsked=e.data.url;return;}signInMail(e.data.url);return;}", DESK)
        self.assertIn("if(id==='mail'&&mailAsked){const asked=mailAsked;mailAsked=null;quietly.delete(id);setTimeout(()=>signInMail(asked),0);return;}", DESK)

    def test_a_page_loaded_quietly_without_a_count_is_loaded_afresh_when_opened(self):
        self.assertIn('if(f&&app&&counted[id]==null&&!(pendingOpen&&pendingOpen.id===id))f.src=app.url;', DESK)

    def test_chat_answers_with_a_number_only_when_signed_in(self):
        self.assertIn("data.type === 'notifications?'", CHAT)
        self.assertIn("tell({ type: 'notifications', unread: total,", CHAT)

    def test_counts_use_the_inbox_lists_and_need_a_signed_in_person(self):
        body = SERVER.split('def counts():')[1]
        self.assertIn("if frappe.session.user == 'Guest':", body)
        self.assertIn('inbox._decide_and_inform(me, today, mine=mine, tasks=tasks)', body)


if __name__ == '__main__':
    unittest.main()
