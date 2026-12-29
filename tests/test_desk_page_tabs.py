"""P369 steps 3 to 5: tabs for pages of the business system, for projects and rooms in Chat and for mailboxes in Mail.

| Situation | What shows | Decided |
| Right-click a link of the left pane or a module | "Open in a new tab"; grey at the limit | 22 and 28 December 2026 |
| × on a tab with unsaved work | "You have unsaved work in <tab>. If you close now, it will be lost.", "Keep working", "Close anyway" | the Windows client's question |
| Chat | a tab for each project | 28 December 2026: "better we start with tabs as projects" |
| Chat, a person with one project | "Show your rooms as tabs?", "Pick rooms", "No", once | 28 December 2026 |
| Chat, rooms | "Chat", the picked rooms with ×, "+" ("Pick a room") | 28 December 2026 |
| Name menu | "Chat tabs": "Projects", "Rooms" | 28 December 2026 |
| Mail | a tab for each mailbox; one mailbox: no row | 28 December 2026 |
| The choice, the rooms, their order, the answer | kept with the person on the server | "the changes should survive multiple logins across TC and WC" |

The whole page in a headless Chrome; Chat, Mail and the business system are stand-ins that speak the messages of the real pages.
Written with AI assistance.
"""
import unittest

from tests import desk_keys_page as keys
from tests import test_desk_windows_client as wc

ERP = """<!doctype html><title>erp</title><div class="body-sidebar"><a class="item-anchor" href="/desk/stock-entry"><span
 class="sidebar-item-label">Stock Entry</span></a><a class="item-anchor" id="out" href="https://other.example.net/x">Out</a></div>
<ul><li data-uf-path="/desk/accounting" id="module">Accounts</li></ul><a id="plain" href="/desk/item/1">Item</a>
<script>window.LOADED=Math.random();parent.postMessage({source:'cloud-session',type:'ready'},'https://erp.example.com');addEventListener('message',e=>{if(e.data&&e.data.type==='unsaved?')parent.postMessage({source:'cloud-session',type:'unsaved',value:false},'https://erp.example.com');});
window.dirty=()=>addEventListener('beforeunload',e=>{e.preventDefault();});</script>"""
# Chat and Mail: the list they hold, and what they were told. Runs before each page's own script.
APP = """if(window.top!==window&&/^(chat|mail)\\./.test(location.hostname)){const chat=location.hostname.startsWith('chat');
window.TOLD=[];window.ROUND=0;window.NOW={project:'',room:'',mailbox:chat?'':'own'};window.BORN=Math.random();
window.LISTS=chat?{projects:[{id:'!n',name:'North <b>1</b>',unread:3},{id:'!s',name:'South',unread:0}],rooms:[{id:'!r1',name:'Site',project:'!n',unread:3},{id:'!r2',name:'Stores',project:'!n',unread:0},{id:'!r3',name:'Office',project:'!s',unread:0}]}
:{mailboxes:[{id:'own',name:'Asha Rao',unread:2},{id:'g',name:'Accounts',unread:5}]};
window.LIST=()=>parent.postMessage({source:'cloud-session',type:'tabs',ready:true,round:ROUND,current:NOW,...LISTS},'https://erp.example.com');
addEventListener('message',e=>{const d=e.data;if(!d||d.source!=='cloud-desk')return;if(d.type==='tabs?')LIST();if(d.type==='tab'){TOLD.push([d.kind,d.id]);if(window.STAY!==true){if(d.kind==='all')NOW.room=NOW.room;else NOW[d.kind]=d.id;}ROUND=d.round;LIST();}});}
"""


@unittest.skipUnless(wc.sync_playwright and wc.CHROME, 'needs Playwright for Python and Chrome')
class PageTabs(keys.Browser):
    def begin(self, one=False, chat=None, **over):
        self.chat = chat or {'view': 'projects', 'rooms': [], 'answered': False, 'one_project': one}
        self.saved = []

        def save(body):
            self.saved.append({k: body[k] for k in ('view', 'rooms', 'answered')})
            self.chat.update(self.saved[-1])
            return {'chat': dict(self.chat)}
        self.erp = {'desk_tabs.get': lambda body: {'chat': dict(self.chat)}, 'desk_tabs.save_chat': save}
        page = self.desk(own=ERP, first=APP + over.pop('more', ''), **over)
        self.settle(page, 6000)
        return page

    def tabs(self, page):
        if page.locator('#ph-filetabs').is_hidden():
            return None
        return page.locator('#ph-filetabs .ph-ftab-name').evaluate_all('l=>l.map(b=>(b.getAttribute("aria-selected")==="true"?"*":"")+b.textContent)')

    def go(self, page, app):
        page.click('[data-app-id=%s],[data-status=%s]' % (app, app))
        self.settle(page)

    def tab(self, page, name):
        page.locator('#ph-filetabs .ph-ftab-name', has_text=name).click()
        self.settle(page)

    def right(self, page, where, frame=None):
        (frame or self.frame(page, 'erp.example.com/desk/')).locator(where).click(button='right')
        page.wait_for_timeout(50)
        return page.locator('#ph-tab-menu .ph-row')

    # The business system.
    def test_a_link_and_a_module_open_in_tabs_of_the_application(self):
        page = self.begin()
        self.go(page, 'erpnext')
        self.assertIsNone(self.tabs(page))
        first = self.frame(page, '/desk/setup/home')
        born = first.evaluate('LOADED')
        menu = self.right(page, '.item-anchor >> nth=0')
        self.assertEqual(menu.all_inner_texts(), ['Open in a new tab'])
        menu.click()
        self.settle(page)
        self.assertEqual(self.tabs(page), ['ERP', '*Stock Entry'])
        self.tab(page, 'ERP')
        self.right(page, '#module', first).click()
        self.settle(page)
        self.assertEqual(self.tabs(page), ['ERP', 'Stock Entry', '*Accounts'])
        self.assertTrue(self.frame(page, '/desk/accounting'))
        self.assertEqual(first.evaluate('LOADED'), born)
        page.locator('.ph-ftab-close').nth(1).click()
        self.settle(page, 3000)
        self.assertEqual(self.tabs(page), ['ERP', '*Stock Entry'])
        self.assertFalse([f for f in page.frames if '/desk/accounting' in f.url])

    def test_other_links_keep_the_menu_of_the_browser(self):
        page = self.begin()
        self.go(page, 'erpnext')
        for where in ('#out', '#plain'):
            self.right(page, where)
            self.assertEqual(page.locator('#ph-tab-menu:not([hidden])').count(), 0, where)

    def test_at_the_limit_the_row_is_grey(self):
        page = self.begin()
        self.go(page, 'erpnext')
        first = self.frame(page, '/desk/setup/home')
        for _ in range(8):
            self.right(page, '.item-anchor >> nth=0', first).click()
            page.wait_for_timeout(50)
            page.locator('#ph-filetabs .ph-ftab-name').first.click()
            page.wait_for_timeout(50)
        self.assertEqual(len(self.tabs(page)), 9)
        row = self.right(page, '.item-anchor >> nth=0', first)
        self.assertEqual(row.get_attribute('aria-disabled'), 'true')
        row.dispatch_event('click')
        self.assertEqual(len(self.tabs(page)), 9)

    def test_unsaved_work_is_asked_about_before_a_tab_closes(self):
        page = self.begin()
        self.go(page, 'erpnext')
        self.right(page, '.item-anchor >> nth=0').click()
        self.settle(page)
        self.frame(page, '/desk/stock-entry').evaluate('dirty()')
        self.tab(page, 'ERP')
        page.locator('.ph-ftab-close').click()
        page.wait_for_timeout(100)
        self.assertEqual(page.locator('#ph-tab-unsaved-text').inner_text(), 'You have unsaved work in Stock Entry. If you close now, it will be lost.')
        self.assertEqual(page.locator('#ph-tab-unsaved button').all_inner_texts(), ['Keep working', 'Close anyway'])
        page.click('#ph-tab-unsaved button[value=stay]')
        self.settle(page)
        self.assertEqual(self.tabs(page), ['ERP', '*Stock Entry'])
        page.locator('.ph-ftab-close').click()
        page.click('#ph-tab-unsaved button[value=leave]')
        self.settle(page)
        self.assertIsNone(self.tabs(page))

    def test_a_link_from_elsewhere_opens_in_the_applications_own_page(self):
        page = self.begin()
        self.go(page, 'erpnext')
        self.right(page, '.item-anchor >> nth=0').click()
        self.settle(page)
        page.evaluate("document.dispatchEvent(new CustomEvent('ph:open',{cancelable:true,detail:{app:'erp',path:'/desk/project/7'}}))")
        self.settle(page, 3000)
        self.assertEqual(self.tabs(page), ['*ERP', 'Stock Entry'])
        self.assertTrue(self.frame(page, '/desk/project/7'))

    # Mail.
    def test_each_mailbox_is_a_tab_of_one_mail_page(self):
        page = self.begin()
        self.go(page, 'mail')
        mail = self.frame(page, 'mail.example.com')
        born = mail.evaluate('BORN')
        self.assertEqual(self.tabs(page), ['*Asha Rao2', 'Accounts5'])
        self.assertEqual(page.locator('[data-status=mail] b').inner_text(), '7')
        self.tab(page, 'Accounts')
        self.assertEqual(self.tabs(page), ['Asha Rao2', '*Accounts5'])
        self.assertEqual(mail.evaluate('[TOLD,BORN]'), [[['mailbox', 'g']], born])
        self.assertEqual(len([f for f in page.frames if 'mail.example.com' in f.url]), 1)
        # The page may refuse (unsaved work there): the tab stays where the page is.
        mail.evaluate('window.STAY=true')
        self.tab(page, 'Asha Rao')
        self.assertEqual(self.tabs(page), ['Asha Rao2', '*Accounts5'])
        # The mailbox was taken away: one is left, and no row.
        mail.evaluate("LISTS.mailboxes.pop();NOW.mailbox='own';LIST()")
        self.settle(page)
        self.assertIsNone(self.tabs(page))

    # Chat.
    def test_projects_are_the_tabs_from_the_start(self):
        page = self.begin()
        chat = self.frame(page, 'chat.example.com')
        self.assertEqual(chat.evaluate('TOLD'), [])     # not in front: nothing is told, nothing counts as read
        self.go(page, 'chat')
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])
        self.assertEqual(page.locator('[data-status=chat] b').inner_text(), '3')
        self.assertEqual(page.locator('.ph-ftab-ask').count(), 0)
        self.tab(page, 'South')
        self.assertEqual(chat.evaluate('TOLD'), [['project', '!n'], ['project', '!s']])
        # The person went to a room of the other project inside the page: the mark follows, nothing is told back.
        chat.evaluate("NOW={project:'!n',room:'!r1',mailbox:''};LIST()")
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])
        self.assertEqual(len(chat.evaluate('TOLD')), 2)
        # Loaded again: it is told once more.
        chat.evaluate("ROUND=0;parent.postMessage({source:'cloud-session',type:'ready',signedIn:true},'https://erp.example.com')")
        self.settle(page)
        self.assertEqual(chat.evaluate('TOLD').pop(), ['project', '!n'])
        self.assertEqual(self.saved, [])

    def test_the_thin_clients_mark_in_the_address_changes_no_tab(self):
        for mark in ('0', '1'):
            with self.subTest(thinclient=mark):
                page = self.begin(client=False, query='?thinclient=' + mark, more=keys.THIN if mark == '1' else '')
                self.assertEqual(page.evaluate("localStorage.getItem('thinclient')"), '1' if mark == '1' else None)
                self.go(page, 'chat')
                self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])
                self.tab(page, 'South')
                self.assertEqual(self.frame(page, 'chat.example.com').evaluate('TOLD'), [['project', '!n'], ['project', '!s']])
                self.go(page, 'mail')
                self.assertEqual(self.tabs(page), ['*Asha Rao2', 'Accounts5'])
                self.go(page, 'erpnext')
                self.right(page, '.item-anchor >> nth=0').click()
                self.settle(page)
                self.assertEqual(self.tabs(page), ['ERP', '*Stock Entry'])

    def test_somebody_with_one_project_is_asked_once(self):
        page = self.begin(one=True)
        self.go(page, 'chat')
        self.assertEqual(page.locator('.ph-ftab-ask span').inner_text(), 'Show your rooms as tabs?')
        self.assertEqual(page.locator('.ph-ftab-ask button').all_inner_texts(), ['Pick rooms', 'No'])
        page.locator('.ph-ftab-ask button', has_text='No').click()
        self.settle(page)
        self.assertEqual(page.locator('.ph-ftab-ask').count(), 0)
        self.assertEqual(self.saved, [{'view': 'projects', 'rooms': [], 'answered': True}])

    def test_picked_rooms_are_tabs_and_kept_on_the_server(self):
        page = self.begin(one=True)
        self.go(page, 'chat')
        page.locator('.ph-ftab-ask button', has_text='Pick rooms').click()
        self.assertEqual(page.locator('#ph-pick-room-title').inner_text(), 'Pick a room')
        rows = page.locator('#ph-pick-room-list .ph-row')
        self.assertEqual(rows.evaluate_all('l=>l.map(b=>b.firstChild.data+"|"+b.querySelector("small").textContent)'),
                         ['Site|North <b>1</b>', 'Stores|North <b>1</b>', 'Office|South'])
        rows.nth(1).click()
        rows.nth(0).click()
        page.keyboard.press('Escape')
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*Chat', 'Stores', 'Site3'])
        self.assertEqual(self.saved[-1], {'view': 'rooms', 'rooms': ['!r2', '!r1'], 'answered': True})
        chat = self.frame(page, 'chat.example.com')
        self.tab(page, 'Site')
        self.assertEqual(chat.evaluate('TOLD').pop(), ['room', '!r1'])
        # Going back to "Chat" stays there although the same room is still open in it.
        self.tab(page, 'Chat')
        self.assertEqual(self.tabs(page), ['*Chat', 'Stores', 'Site3'])
        page.locator('#ph-filetabs .ph-ftab-name', has_text='Site').drag_to(page.locator('#ph-filetabs .ph-ftab-name', has_text='Stores'))
        self.settle(page)
        self.assertEqual(self.saved[-1]['rooms'], ['!r1', '!r2'])
        # Another client of the same person starts with the same tabs.
        other = self.begin(chat=dict(self.chat), client=False)
        self.go(other, 'chat')
        self.assertEqual(self.tabs(other), ['*Chat', 'Site3', 'Stores'])
        other.locator('.ph-ftab-close').first.click()
        self.settle(other)
        self.assertEqual(self.saved[-1]['rooms'], ['!r2'])

    def test_a_room_that_is_gone_leaves_the_row(self):
        page = self.begin(chat={'view': 'rooms', 'rooms': ['!r1', '!r3'], 'answered': True, 'one_project': False})
        self.go(page, 'chat')
        self.tab(page, 'Site')
        chat = self.frame(page, 'chat.example.com')
        chat.evaluate("parent.postMessage({source:'cloud-session',type:'tabs',ready:false,round:ROUND,projects:[],rooms:[]},'https://erp.example.com')")
        self.settle(page)
        self.assertEqual(self.tabs(page), ['Chat', '*Site3', 'Office'])
        chat.evaluate("LISTS.rooms.shift();NOW.room='';LIST()")
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*Chat', 'Office'])

    def test_the_name_menu_changes_the_tabs(self):
        page = self.begin()
        self.go(page, 'chat')
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-chat-tabs').inner_text().split(), ['Chat', 'tabs', 'Projects', 'Rooms'])
        page.click('[data-chat-tabs=rooms]')
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*Chat'])
        self.assertEqual(page.locator('.ph-ftab-plus').get_attribute('aria-label'), 'Pick a room')
        page.click('[data-chat-tabs=projects]')
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])

    def test_without_the_servers_answer_chat_stays_as_it_was(self):
        self.erp = {}
        page = self.desk(own=ERP, first=APP)
        self.settle(page, 6000)
        self.go(page, 'chat')
        self.assertIsNone(self.tabs(page))
        self.assertTrue(page.locator('#ph-chat-tabs').is_hidden())
        self.assertEqual(self.frame(page, 'chat.example.com').evaluate('TOLD'), [])

    def test_a_list_from_another_page_counts_for_nothing(self):
        page = self.begin()
        self.go(page, 'chat')
        self.frame(page, 'mail.example.com').evaluate("parent.postMessage({source:'cloud-session',type:'tabs',ready:true,round:1,current:{},projects:[],rooms:[]},'https://erp.example.com')")
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])

    def test_a_change_the_server_did_not_take_is_sent_again(self):
        page = self.begin()
        self.go(page, 'chat')
        good, self.erp['desk_tabs.save_chat'] = self.erp['desk_tabs.save_chat'], {'error': 'x'}
        page.evaluate("document.querySelector('[data-chat-tabs=rooms]').click()")
        self.settle(page)
        self.assertEqual(self.saved, [])
        self.erp['desk_tabs.save_chat'] = good
        self.settle(page, 16000)
        self.assertEqual(self.saved, [{'view': 'rooms', 'rooms': [], 'answered': True}])

    # The row and the list stand still under the hand (review, 28 December 2026).
    def news(self, page, what):
        self.frame(page, 'chat.example.com').evaluate(what + ';LIST()')
        page.wait_for_timeout(60)

    def middle(self, page, name):
        box = page.locator('#ph-filetabs .ph-ftab-name', has_text=name).bounding_box()
        return box['x'] + 12, box['y'] + box['height'] / 2

    def test_a_click_counts_although_a_list_comes_while_the_button_is_down(self):
        page = self.begin()
        self.go(page, 'chat')
        page.mouse.move(*self.middle(page, 'South'))
        page.mouse.down()
        self.news(page, "LISTS.projects[1].name='South Yard';LISTS.projects[1].unread=4")
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'], 'it waits')
        page.mouse.up()
        self.settle(page)
        self.assertEqual(self.tabs(page), ['North <b>1</b>3', '*South Yard4'])

    def test_a_new_number_leaves_the_row_the_focus_and_the_scrolled_place(self):
        page = self.begin()
        self.go(page, 'chat')
        self.news(page, "for(let i=0;i<30;i++)LISTS.projects.push({id:'!x'+i,name:'A long project name '+i,unread:0})")
        page.evaluate("""()=>{const r=document.getElementById('ph-filetabs');window.AT=r.querySelectorAll('.ph-ftab-name')[20];AT.focus();r.scrollLeft=700;}""")
        state = "()=>[document.activeElement===AT,AT.isConnected,document.getElementById('ph-filetabs').scrollLeft]"
        self.news(page, 'LISTS.projects[20].unread=8;LISTS.projects[0].unread=0')
        self.assertEqual(page.evaluate(state), [True, True, 700])
        self.assertTrue(self.tabs(page)[20].endswith('188'), self.tabs(page)[20])
        self.assertEqual(self.tabs(page)[0], '*North <b>1</b>')
        # A tab more: built anew, and the focus and the place stay all the same.
        self.news(page, "LISTS.projects.push({id:'!new',name:'New',unread:0})")
        self.assertEqual(self.tabs(page)[-1], 'New')
        self.assertEqual(page.evaluate("()=>[document.activeElement.textContent,document.getElementById('ph-filetabs').scrollLeft]"), ['A long project name 188', 700])

    def test_a_list_that_comes_while_a_tab_is_dragged_does_not_end_the_drag(self):
        page = self.begin(chat={'view': 'rooms', 'rooms': ['!r1', '!r2'], 'answered': True, 'one_project': False})
        self.go(page, 'chat')
        page.mouse.move(*self.middle(page, 'Stores'))
        page.mouse.down()
        x, y = self.middle(page, 'Site')
        page.mouse.move(x + 20, y, steps=4)
        self.news(page, "LISTS.rooms[0].name='Site office'")
        self.assertEqual(self.tabs(page), ['*Chat', 'Site3', 'Stores'])
        page.mouse.move(x, y, steps=2)
        page.mouse.up()
        self.settle(page)
        self.assertEqual(self.tabs(page), ['*Chat', 'Stores', 'Site office3'])
        self.assertEqual(self.saved[-1]['rooms'], ['!r2', '!r1'])

    def test_a_release_that_never_comes_holds_the_row_ten_seconds(self):
        page = self.begin()
        self.go(page, 'chat')
        page.locator('#ph-filetabs .ph-ftab-name').first.dispatch_event('pointerdown')
        self.news(page, "LISTS.projects[1].name='South Yard'")
        self.settle(page, 8000)
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South'])
        self.settle(page, 3000)
        self.assertEqual(self.tabs(page), ['*North <b>1</b>3', 'South Yard'])

    def test_the_list_of_rooms_stands_still_too(self):
        page = self.begin(chat={'view': 'rooms', 'rooms': [], 'answered': True, 'one_project': False})
        self.go(page, 'chat')
        self.news(page, "for(let i=10;i<50;i++)LISTS.rooms.push({id:'!x'+i,name:'Room '+i,project:'!n',unread:0})")
        page.locator('.ph-ftab-plus').click()
        rows = page.locator('#ph-pick-room-list .ph-row')
        page.evaluate("()=>{const l=document.getElementById('ph-pick-room-list');window.AT=l.children[20];AT.focus({preventScroll:true});l.scrollTop=300;}")
        self.news(page, 'LISTS.rooms[5].unread=2')
        self.assertEqual(page.evaluate("()=>[document.activeElement===AT,document.getElementById('ph-pick-room-list').scrollTop]"), [True, 300])
        name = rows.nth(20).evaluate('b=>b.firstChild.data')
        rows.nth(20).scroll_into_view_if_needed()
        box = rows.nth(20).bounding_box()
        page.mouse.move(box['x'] + 20, box['y'] + 10)
        page.mouse.down()
        self.news(page, "LISTS.rooms.push({id:'!a',name:'A new one',project:'!n',unread:0})")
        self.assertEqual(rows.count(), 43, 'it waits')
        page.mouse.up()
        self.settle(page)
        self.assertEqual(rows.count(), 44)
        self.assertEqual(self.tabs(page), ['*Chat', name])
        self.assertEqual(page.locator('#ph-pick-room-list [aria-pressed=true]').evaluate_all('l=>l.map(b=>b.firstChild.data)'), [name])

    def test_a_change_made_while_the_server_is_read_is_kept_although_the_read_fails(self):
        page = self.begin()
        self.go(page, 'chat')
        page.evaluate("""()=>{const real=window.fetch;window.fetch=(u,o)=>String(u).endsWith('desk_tabs.get')?new Promise((_,no)=>{window.FAIL=()=>{window.fetch=real;no(new Error('down'));};}):real(u,o);}""")
        self.go(page, 'mail')
        page.clock.run_for(61000)
        self.go(page, 'chat')
        self.assertTrue(page.evaluate('!!window.FAIL'), 'the read is under way')
        page.evaluate("document.querySelector('[data-chat-tabs=rooms]').click()")
        self.settle(page)
        self.assertEqual(self.saved, [])
        page.evaluate('FAIL()')
        self.settle(page, 2000)
        self.assertEqual(self.saved, [{'view': 'rooms', 'rooms': [], 'answered': True}])

    def test_many_changes_while_the_server_is_down_are_one_try_each_time(self):
        page = self.begin()
        self.go(page, 'chat')
        tries = []
        self.erp['desk_tabs.save_chat'] = lambda body: tries.append(body['view']) or {'error': 'x'}
        for view in ('rooms', 'projects', 'rooms', 'projects', 'rooms'):
            page.evaluate("v=>document.querySelector('[data-chat-tabs='+v+']').click()", view)
            self.settle(page)
        del tries[:]
        self.settle(page, 16000)
        self.assertEqual(tries, ['rooms'])


if __name__ == '__main__':
    unittest.main()
