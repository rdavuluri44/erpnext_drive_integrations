"""The Desk tells of a call in Chat while another application is in front (owner, 31 December 2026).

| Situation | The Desk |
| Somebody calls | "Ravi is calling." with Join and Decline, before every other message |
| A call starts in a room | "Call started in Accounts." with Join and a × |
| Answered elsewhere, over, or its time is up | the message goes |
| Chat itself is seen | nothing: Chat's own window tells |
| The Windows client | gets the same call, for the notice while its window is put away |

The whole page in a headless Chrome, with a stand-in for Chat's page. The real Chat page and a real call: integrations/chat/call-test/two_people.py.
Written with AI assistance.
"""
import unittest

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc

CALL = {'type': 'call', 'id': '$one', 'room': '!a:chat.example.net', 'name': 'Ravi', 'direct': True, 'left': 90000}
IN_ROOM = {**CALL, 'id': '$two', 'name': 'Accounts', 'direct': False}
CLIENT = "window.EXTRA={call:c=>{SAID.push(['call',c]);}};"


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def open(self, client=False, front='drive', first=''):
        page = self.base(client=client, first=first)
        self.run_on(page, 6000)      # Chat is loaded, hidden, a few seconds after the Desk
        self.chat = next(f for f in page.frames if f.url.startswith('https://chat.example.com'))
        self.chat.evaluate("window.GOT=[];addEventListener('message',e=>{if(/^call-/.test(e.data&&e.data.type))GOT.push([e.data.type,e.data.id]);})")
        if front:
            self.front(page, front)
        return page

    def front(self, page, app):
        page.click('#ph-status [data-status=chat]' if app == 'chat' else '[data-app-id=%s]' % app)
        self.run_on(page, 1000)

    def chat_says(self, page, *said, frame=None):
        for one in said:
            (frame or self.chat).evaluate("m=>parent.postMessage(Object.assign({source:'cloud-session'},m),'https://erp.example.com')", one)
        page.wait_for_timeout(50)
        self.run_on(page, 1000)

    def got(self):
        return self.chat.evaluate('GOT')

    def in_front(self, page):
        return page.evaluate("[...document.querySelectorAll('.ph-frame')].filter(f=>!f.hidden).map(f=>f.name.replace('place-holder-',''))")

    def test_chat_has_its_size_while_hidden_and_nobody_sees_or_reaches_it(self):
        page = self.open(front='')
        how = "(()=>{const f=document.querySelector('[name=place-holder-chat]'),r=f.getBoundingClientRect(),s=getComputedStyle(f);return[f.hidden,r.width>800&&r.height>500,s.visibility,document.elementFromPoint(600,400)===f];})()"
        grab = "window.focus();document.getElementById('f').focus();"
        self.chat.evaluate(grab)
        page.wait_for_timeout(50)
        self.run_on(page, 1000)
        self.assertNotEqual(page.evaluate('document.activeElement.name'), 'place-holder-chat', 'the hidden page cannot keep the keyboard')
        self.assertEqual(page.evaluate(how), [True, True, 'hidden', False], 'Home')
        self.front(page, 'drive')
        self.assertEqual(page.evaluate(how), [True, True, 'hidden', False], 'another application')
        self.assertTrue(page.locator('[name=place-holder-drive]').is_visible())
        self.front(page, 'chat')
        self.assertEqual(page.evaluate(how), [False, True, 'visible', True])
        self.assertFalse(page.locator('[name=place-holder-drive]').is_visible())

    def test_the_hidden_chat_gives_the_keyboard_back_to_whoever_had_it(self):
        page = self.open()
        who = "document.activeElement.name||document.activeElement.id"
        for had, name in (("document.querySelector('[name=place-holder-drive]').focus()", 'place-holder-drive'), ("document.getElementById('ph-home').focus()", 'ph-home')):
            page.evaluate(had)
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate(who), name)
            self.chat.evaluate("window.focus()")
            page.wait_for_timeout(50)
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate(who), name)
            self.assertFalse(self.chat.evaluate('document.hasFocus()'))

    def test_what_is_in_front_is_as_large_as_before_and_the_keys_of_the_desk_work(self):
        page = self.open(client=True)      # the Desk's keys are taken in the clients, not in a plain browser
        look = "(()=>{const b=e=>{const r=e.getBoundingClientRect();return[r.x,r.y,r.width,r.height];};return[b(document.querySelector('[name=place-holder-drive]')),b(document.getElementById('ph-frames')),b(document.getElementById('ph-top')),document.documentElement.scrollWidth,document.documentElement.scrollHeight];})()"
        seen = []
        for old in (False, True):
            if old:      # the same page without the rules of the hidden Chat
                self.assertEqual(page.evaluate("(()=>{let n=0;for(const s of document.styleSheets)for(let i=s.cssRules.length;i--;)if((s.cssRules[i].selectorText||'').includes('place-holder-chat')){s.deleteRule(i);n++;}return n;})()"), 2)
            for width, size in ((1280, '100%'), (1280, '125%'), (600, '100%'), (600, '125%'), (360, '100%')):
                page.set_viewport_size({'width': width, 'height': 800})
                page.evaluate("s=>{document.documentElement.style.fontSize=s;}", size)
                self.run_on(page, 1000)
                seen.append(page.evaluate(look))
            page.set_viewport_size({'width': 1280, 'height': 800})
            self.run_on(page, 1000)
            page.keyboard.press('Alt+Space')
            page.locator('#ph-commands').wait_for(state='visible')
            page.keyboard.press('Escape')
            page.locator('#ph-commands').wait_for(state='hidden')
        self.assertEqual(seen[:5], seen[5:])

    def test_without_the_right_to_chat_there_is_no_frame(self):
        page = self.base(client=False, apps=[a for a in wc.APPS if a['id'] != 'chat'])
        self.run_on(page, 6000)
        self.assertEqual(page.locator('[name=place-holder-chat]').count(), 0)

    def test_somebody_calls_and_is_declined(self):
        page = self.open()
        self.assertEqual(self.notice(page), '')
        self.chat_says(page, CALL)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Ravi is calling.', ['Join', 'Decline']))
        self.press(page, 'Decline')
        self.run_on(page, 1000)
        self.assertEqual((self.got(), self.notice(page), self.in_front(page)), ([['call-decline', '$one']], '', ['drive']), 'the other work stays in front')
        self.chat_says(page, CALL)
        self.assertEqual(self.notice(page), '', 'answered: the same call does not come back')

    def test_join_opens_chat_and_leaves_the_other_work_as_it_is(self):
        page = self.open()
        drive = next(f for f in page.frames if f.url.startswith('https://drive.example.com'))
        drive.evaluate('window.SAME=1')
        self.chat_says(page, CALL)
        self.press(page, 'Join')
        self.run_on(page, 1000)
        self.assertEqual((self.got(), self.notice(page), self.in_front(page)), ([['call-join', '$one']], '', ['chat']))
        self.assertEqual(drive.evaluate('window.SAME'), 1)

    def test_a_call_in_a_room_is_joined_or_closed(self):
        page = self.open()
        self.chat_says(page, IN_ROOM)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Call started in Accounts.', ['Join', '×']))
        page.click('#ph-notice-acts >> text="×"')
        self.run_on(page, 2000)
        self.assertEqual((self.notice(page), self.got()), ('', []), 'closed here only: nobody in the room is told')

    def test_it_goes_when_the_call_is_over(self):
        page = self.open()
        self.chat_says(page, CALL)
        self.chat_says(page, {'type': 'call-end', 'id': '$other'})
        self.assertEqual(self.notice(page), 'Ravi is calling.')
        self.chat_says(page, {'type': 'call-end', 'id': '$one'})
        self.assertEqual(self.notice(page), '')
        self.chat_says(page, {**CALL, 'id': '$three', 'left': 5000})
        self.assertEqual(self.notice(page), 'Ravi is calling.')
        self.run_on(page, 6000)
        self.assertEqual(self.notice(page), '', 'its time is up, also when Chat says nothing more')
        self.chat_says(page, {**CALL, 'id': '$four'}, {'type': 'ready', 'signedIn': True})
        self.assertEqual(self.notice(page), '', 'Chat was loaded again: it tells again what still rings')

    def test_chat_itself_in_front_has_its_own_window(self):
        page = self.open(front='chat')
        self.chat_says(page, CALL)
        self.assertEqual(self.notice(page), '')
        self.front(page, 'drive')
        self.assertEqual(self.notice(page), 'Ravi is calling.')
        self.front(page, 'chat')
        self.assertEqual(self.notice(page), '', 'never both')
        self.chat_says(page, {'type': 'call-end', 'id': '$one'}, {**CALL, 'id': '$early', 'window': False})
        self.assertEqual(self.notice(page), 'Ravi is calling.', 'a call from before the page was loaded has no window in Chat')

    def test_one_at_a_time_the_newest_one_to_one_call_first(self):
        self.answers('file_requests.news', {'ok': True, 'news': [{'id': 'r1', 'event': 'declined', 'sender': 'Kumar', 'subject': ''}]})
        page = self.open(front='')
        self.chat_says(page, IN_ROOM)
        self.assertEqual(self.notice(page), 'Call started in Accounts.')
        self.run_on(page, 16000)
        self.assertTrue(self.called('news'))
        self.assertEqual(self.notice(page), 'Call started in Accounts.', 'before every other message, also a newer one')
        self.chat_says(page, CALL, {**CALL, 'id': '$new', 'name': 'Meera'}, {**IN_ROOM, 'id': '$later', 'name': 'Stores'})
        self.assertEqual(self.notice(page), 'Meera is calling.')
        for name in ('Ravi is calling.', 'Call started in Stores.'):
            self.press(page, 'Decline')
            self.run_on(page, 1000)
            self.assertEqual(self.notice(page), name)
        for one in ('$two', '$later'):
            self.chat_says(page, {'type': 'call-end', 'id': one})
        self.assertEqual(self.notice(page), 'Kumar will not send the file you were waiting for.', 'and the other message is still there')

    def test_only_chat_may_say_it_and_a_name_is_plain_text(self):
        page = self.open()
        drive = next(f for f in page.frames if f.url.startswith('https://drive.example.com'))
        self.chat_says(page, CALL, frame=drive)
        for bad in ({'id': ''}, {'id': 5}, {'id': 'x' * 301}, {'name': ''}, {'name': ' \u200b '}, {'name': None}, {'direct': 'yes'}, {'left': 0}, {'left': 600001}, {'left': 'x'}):
            self.chat_says(page, {**CALL, **bad})
        self.assertEqual(self.notice(page), '')
        self.chat_says(page, {**CALL, 'name': '<img src=x onerror=1>\n\u202eRavi' + 'i' * 100})
        self.assertEqual(self.notice(page), ('<img src=x onerror=1> Ravi' + 'i' * 100)[:80] + ' is calling.')
        self.assertEqual(page.locator('#ph-notice img').count(), 0)

    def test_the_keyboard_stays_where_it_is_and_reaches_the_buttons(self):
        page = self.open(client=True, front='')
        page.keyboard.press('Alt+Space')
        page.locator('#ph-commands').wait_for(state='visible')
        page.fill('#ph-cmd-find', 'half')
        self.chat_says(page, CALL)
        page.keyboard.type(' a word')
        self.assertEqual(page.input_value('#ph-cmd-find'), 'half a word')
        page.keyboard.press('Escape')
        self.assertEqual(page.get_attribute('#ph-notice-text', 'role'), 'status', 'read aloud, without taking the keyboard')
        self.assertEqual(page.evaluate("[...document.querySelectorAll('#ph-notice-acts button')].map(b=>b.tabIndex>=0&&!b.disabled)"), [True, True])

    def test_the_windows_client_gets_the_call_without_a_word_in_its_other_notices(self):
        page = self.open(client=True, first=CLIENT, front='chat')
        self.assertEqual(self.said(page, 'call'), [])
        self.chat_says(page, CALL)
        told = self.said(page, 'call')
        self.assertEqual([(c[0]['name'], c[0]['room'], 80000 < c[0]['left'] <= 90000) for c in told], [('Ravi', False, True)], 'also while Chat is in front: the window may be put away')
        self.run_on(page, 3000)
        self.assertEqual(len(self.said(page, 'call')), 1, 'told once')
        self.chat_says(page, {'type': 'call-end', 'id': '$one'})
        self.assertEqual(self.said(page, 'call')[-1], [None])
        self.assertNotIn('Ravi', str(self.said(page, 'notify')))

    def test_an_older_windows_client_breaks_nothing(self):
        page = self.open(client=True)
        self.chat_says(page, CALL)
        self.assertEqual(self.notice(page), 'Ravi is calling.')


if __name__ == '__main__':
    unittest.main()
