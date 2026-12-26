"""The Desk's fixed place for messages, help inside the Desk with its covering, outside websites in both clients, downloads into
Drive and the archive's notes (P198, P347, P374, P397; owner, 26 December 2026; integrations/desktop-client/CONTRACT.md,
sections 16, 17, 18 and 20). The texts are the agreed ones, word for word.

`InNode` runs the pure parts of the page; `InABrowser` the whole page in a headless Chrome with stand-ins for the ERP, for
Drive's page, for the Windows client, for the thin client's extension and for the picture's program
(tests/test_desk_windows_client.py has the common ones). Nothing leaves this computer. Written with AI assistance.
"""
import json
import shutil
import unittest
from urllib.parse import quote

try:
    from tests import test_desk_windows_client as wc
except ImportError:
    import test_desk_windows_client as wc

PAGE, SCRIPT = wc.PAGE, wc.SCRIPT


RELAY_PASS = 'c' * 32 + '/1-' + 'a' * 64 + '-' + 'b' * 64   # as support_help.relay_api.address makes it


def part(name):
    return SCRIPT[SCRIPT.index('/* %s-BEGIN */' % name):SCRIPT.index('/* %s-END */' % name)]


# ---------- the pure parts

COVER = part('P347-MODEL') + r"""
/* a clock of our own; the client answers a cover after `slow` ms, or never (-1) */
let onPaint=()=>{},now=0,seq=0,slow=10,page='home',list=[[0,0,1,1]];const timers=new Map(),log=[];
const later=(f,ms)=>{timers.set(++seq,{f,at:now+ms});return seq;},never=t=>timers.delete(t);
const settle=async()=>{for(let i=0;i<40;i++)await null;};
async function run(ms){const end=now+ms;for(;;){await settle();const next=[...timers].filter(x=>x[1].at<=end).sort((a,b)=>a[1].at-b[1].at||a[0]-b[0])[0];if(!next)break;timers.delete(next[0]);now=next[1].at;next[1].f();}now=end;await settle();}
const c=helpCovering({cover:m=>{log.push(m.all?'all':JSON.stringify(m.boxes));seqs.push(m.seq);return slow<0?new Promise(()=>{}):new Promise(r=>later(()=>r(true),slow));},
 hold:on=>log.push(on?'hold':'free'),boxes:async()=>typeof list==='function'?list():list,same:()=>page,painted:async()=>onPaint(),failed:()=>log.push('failed'),later,never});const seqs=[];
const cut=()=>log.splice(0);
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class InNode(unittest.TestCase):
    def cover(self, steps):
        return wc.node(COVER + '(async()=>{const out=[];' + steps + 'console.log(JSON.stringify(out));})();')

    def test_a_view_starts_covered_and_every_change_covers_first(self):
        out = self.cover("""c.start();out.push(cut());await run(300);out.push(cut());
page='erp /desk/a';list=[];c.changed();out.push(cut());await run(5);out.push(cut());await run(300);out.push(cut());
c.changed();await run(400);out.push(cut());c.changed(true);await run(400);out.push(cut());out.push(seqs.every((x,i)=>x===i+1));""")
        self.assertEqual(out[0], [], 'covered by itself: nothing to say yet')
        self.assertEqual(out[1], ['[[0,0,1,1]]'])
        self.assertEqual(out[2], ['hold'], 'the new page is not painted, at once')
        self.assertEqual(out[3], ['all'], 'and stays so until the client says ok')
        self.assertEqual(out[4], ['free', '[]'], 'the person goes on, the picture opens once it is quiet')
        self.assertEqual(out[5], [], 'nothing changed')
        self.assertEqual(out[6], ['hold', 'all', 'free', '[]'], 'a scroll or a new size covers in any case')
        self.assertTrue(out[7], 'the numbers rise one by one')

    def test_no_answer_ends_the_view_and_never_holds_the_person_longer(self):
        out = self.cover("""c.start();await run(300);cut();slow=-1;page='b';c.changed();await run(1900);out.push(cut(),c.on());await run(200);out.push(cut(),c.on());""")
        self.assertEqual(out, [['hold', 'all'], True, ['failed', 'free'], False], 'the view is closed first')

    def test_when_frappe_has_drawn_the_address(self):
        """Frappe 16's own objects, one kind of page after the other; `path` is the address without the shell in front."""
        out = wc.node(part('P347-MODEL') + r"""
const page=(label,more)=>Object.assign({label,getClientRects:()=>[1],querySelector:()=>null},more);
const F=(at,shown,more)=>({frappe:Object.assign({router:{current_route:at,routes:{item:{doctype:'Item'},'stock-settings':{doctype:'Stock Settings'}},private_workspace:s=>s==='mine'?{name:'Mine-a'}:null},container:{page:shown},workspaces:{home:{name:'Home'}},workspace:{_page:{name:'Home'}}},more&&more.frappe),cur_frm:more&&more.frm});
const t=(path,w)=>{w.frappe.router.path_on_screen=()=>path;return helpDrawn(w,path);};
const frm=(doctype,docname,drawn=docname)=>({doctype,docname,doc:{name:docname},layout:{doc:{name:drawn}}});
const form=(path,at,f)=>t(path,F(at,page(f.doctype,{frm:f}),{frm:f}));
const rep=(q,shown)=>t('/desk/query-report/Stock%20Ledger',F(['query-report','Stock Ledger'],page('query-report',shown),{frappe:{query_report:q}}));
console.log(JSON.stringify([
[form('/desk/item/A%2F1/2',['Form','Item','A/1/2'],frm('Item','A/1/2')),form('/desk/stock-settings',['Form','Stock Settings','Stock Settings'],frm('Stock Settings','Stock Settings'))],
[form('/desk/item/B',['Form','Item','A'],frm('Item','A')),form('/desk/item/B',['Form','Item','B'],frm('Item','A')),form('/desk/item/B',['Form','Item','B'],frm('Item','B','A')),form('/desk/user/B',['Form','User','B'],frm('User','B')),t('/desk/item/B',F(['Form','Item','B'],page('User'),{frm:frm('Item','B')}))],
[t('/desk/item',F(['List','Item','List'],page('List/Item/List'))),t('/desk/item/view/kanban/Mine',F(['List','Item','Kanban','Mine'],page('List/Item/Kanban/Mine'))),t('/desk/item/view/tree',F(['Tree','Item'],page('Tree/Item')))],
[t('/desk/item',F(['List','Item','List'],page('Form/Item'))),t('/desk/item/view/kanban/Pay',F(['List','Item','Kanban','Mine'],page('List/Item/Kanban/Mine')))],
[t('/desk/home',F(['Workspaces','Home'],page('Workspaces'))),t('/desk/private/mine',F(['Workspaces','private','Mine-a'],page('Workspaces'),{frappe:{workspace:{_page:{name:'Mine-a'}}}}))],
[t('/desk/home',F(['Workspaces','Home'],page('Workspaces'),{frappe:{workspace:{_page:{name:'Pay'}}}})),t('/desk/home',F(['Workspaces','Home'],page('Workspaces',{querySelector:()=>({})})))],
[rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:{}}),rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:null})],
[rep({report_name:'Salary Register',report_doc:{name:'Salary Register'},datatable:{}}),rep({report_name:'Stock Ledger',report_doc:{name:'Salary Register'},datatable:null}),rep({report_name:'Stock Ledger',report_doc:{name:'Stock Ledger'},datatable:null},{querySelector:()=>({})})],
[t('/desk/leaderboard',F(['leaderboard'],page('leaderboard')))],
[t('/desk/print/Item/A',F(['print','Item','A'],page('print'))),t('/desk',F([],page('home'))),t('/insights',F(['insights'],page('insights'))),helpDrawn({},'/desk/home'),t('/desk/leaderboard',F(['leaderboard'],page('leaderboard',{getClientRects:()=>[]})))]]));""")
        for i, kind in enumerate(('form', 'list', 'workspace', 'report', 'page')):
            self.assertEqual((set(out[2 * i]), set(out[2 * i + 1])), ({True}, {False}), (kind, out[2 * i], out[2 * i + 1]))

    def test_a_change_while_the_erp_is_asked_keeps_the_cover(self):
        out = self.cover("""let answer;list=()=>new Promise(r=>answer=r);c.start();await run(300);page='b';c.changed();answer([]);await run(100);out.push(cut());
list=[[1,2,3,4]];await run(300);out.push(cut());list=new Array(33).fill([0,0,1,1]);page='c';c.changed();await run(400);out.push(cut());
list=()=>{throw new Error('x');};page='d';c.changed(true);await run(400);out.push(cut());""")
        self.assertEqual(out[0], [], 'the answer for the page before opens nothing')
        self.assertEqual(out[1], ['[[1,2,3,4]]'])
        self.assertEqual(out[2], ['hold', 'all', 'free'], 'more than 32 boxes: all of it stays covered')
        self.assertEqual(out[3], [], 'and an error too')

    def test_boxes_of_a_moment_ago_are_never_sent_for_what_shows_now(self):
        """A page goes quiet, or something opens, without a word, while the boxes are worked out."""
        out = self.cover("""list=()=>page==='home'?[]:[[0,0,1,1]];onPaint=()=>{page='other';onPaint=()=>{};};c.start();await run(300);out.push(cut());await run(300);out.push(cut());""")
        self.assertEqual(out, [[], ['[[0,0,1,1]]']])

    def test_what_another_program_paints_waits_for_the_cover(self):
        out = self.cover("""let gone='';c.covered().then(()=>gone+='none ');await run(1);c.start();c.covered().then(()=>gone+='start ');await run(300);
c.covered().then(()=>gone+='covered ');await run(5);out.push(gone);await run(10);out.push(gone);slow=-1;c.changed(true);await run(300);c.changed(true);c.covered().then(()=>gone+='ended');await run(3000);out.push(gone,c.on());""")
        self.assertEqual(out, ['none start ', 'none start covered ', 'none start covered ended', False])

    def test_boxes_are_pixels_of_the_picture_rounded_outwards(self):
        out = wc.node(part('P347-MODEL') + """const b=(r,d,x,y)=>helpBox({left:r[0],top:r[1],right:r[2],bottom:r[3]},d,{x,y},1000,600);
console.log(JSON.stringify([b([0,44,1000,600],1,0,0),b([10.2,44.5,20.1,50],1.25,0,0),b([-5,-5,2000,900],1,0,0),b([0,0,10,10],2,100,50),b([5,5,5,9],1,0,0),b([1200,0,1300,10],1,0,0)]));""")
        self.assertEqual(out, [[0, 44, 1000, 556], [12, 55, 14, 8], [0, 0, 1000, 600], [200, 100, 20, 20], None, None])

    def test_only_this_sites_relay(self):
        good = f'/support-relay/{RELAY_PASS}'
        ask = lambda urls, site: wc.node(part('P347-MODEL') + 'console.log(JSON.stringify(%s.map(u=>helpRelay(u,%s))));' % (json.dumps(urls), json.dumps(site)))
        yes = ['wss://erp.example.com' + good, good, 'https://erp.example.com' + good, 'wss://help.example.com' + good, 'wss://help.erp.example.com' + good]
        no = ['ws://erp.example.com' + good, 'wss://evil.example.net' + good, '//evil.example.net' + good, 'wss://evilexample.com' + good, 'wss://example.com' + good,
              'wss://help.example.com:444' + good, good + '?ticket=1', good + '#x', '/support-relay/../x', '/other/ab', '/support-relay/' + 'c' * 32, good + '0',
              'wss://a@erp.example.com' + good, None]
        self.assertEqual(ask(yes + no, 'https://erp.example.com'),
                         ['wss://erp.example.com' + good] * 3 + ['wss://help.example.com' + good, 'wss://help.erp.example.com' + good] + [''] * len(no))
        self.assertEqual(ask(['wss://help.example.com' + good, 'wss://other.com' + good], 'https://example.com'), ['wss://help.example.com' + good, ''])

    def test_the_archives_texts(self):
        out = wc.node(part('P198-ARCHIVE') + """console.log(JSON.stringify([{name:'Plan.pdf',event:'arrived',until:'2027-03-14 10:00:00'},{name:'Plan.pdf',event:'late'},{name:'Plan.pdf',event:'failed'},
{name:'Plan.pdf',event:'arrived',until:'soon'},{event:'late'},{name:'x',event:'new'},null].map(archiveText)));""")
        self.assertEqual(out, ['Plan.pdf is back from the archive. You can open it until 14 March.', 'Plan.pdf is taking longer than 24 hours. Your administrator has been told.',
                               'Plan.pdf could not be brought back. Your administrator has been told.', '', '', '', ''])

    def test_which_downloads_are_in_drive_already(self):
        drive = 'https://drive.example.com'
        urls = [drive + '/dav/spaces/a/b.pdf', drive + '/remote.php/dav/spaces/a/b.pdf', drive + '/dav/public-files/tok/b.pdf', drive + '/archiver?id=1',
                drive + '/dav/meta/a/v/123', 'https://mail.example.com/dav/x', 'blob:https://drive.example.com/1', None]
        out = wc.node(part('P374-MODEL') + 'console.log(JSON.stringify(%s.map(u=>webInDrive(u,%s))));' % (json.dumps(urls), json.dumps(drive)))
        self.assertEqual(out, [True, True, False, False, False, False, False, False])

    def test_the_site_of_a_host_is_the_longest_that_covers_it(self):
        sites = [{'id': 'a', 'name': 'A', 'url': 'https://a.example', 'hosts': ['a.example']}, {'id': 'b', 'name': 'B', 'url': 'https://b.a.example', 'hosts': ['b.a.example']},
                 {'id': 'bad', 'name': 'x', 'url': 'http://c.example', 'hosts': ['c.example']}]
        out = wc.node(part('P374-MODEL') + 'const s=webSiteList(%s);console.log(JSON.stringify(["x.a.example","B.A.example","nota.example","c.example","",null,"a.example/x"].map(h=>webSiteOf(h,s))));' % json.dumps(sites))
        self.assertEqual(out, ['a', 'b', '', '', '', '', ''])


# ---------- the whole page

SUPPORT = """window.CAN=['lock','keys-1225','support','web'];window.COVERS=[];window.OPENED_VIEWS=[];window.OK=true;window.GIVEN=[];window.WEB=[];
window.EXTRA={support:{open:id=>{OPENED_VIEWS.push(id);return Promise.resolve();},cover:m=>{COVERS.push(Object.assign({held:document.documentElement.classList.contains('ph-view-hold')},m));return OK?Promise.resolve({ok:true}):new Promise(()=>{});},close:()=>{OPENED_VIEWS.push('close');},on:(e,f)=>{window.VIEW=f;}},
web:{sites:l=>{WEB.push(['sites',l.map(s=>s.id)]);},open:id=>{WEB.push(['open',id]);return Promise.resolve({ok:true});},show:()=>Promise.resolve(),hide:()=>{WEB.push(['hide']);return Promise.resolve();},give:x=>{GIVEN.push(x.name);return Promise.resolve();},on:(e,f)=>{window.OUTSIDE=f;}}};"""
SITE = {'id': 'tax', 'name': 'Tax', 'url': 'https://tax.example.net/', 'hosts': ['tax.example.net'], 'media': False, 'upload': False, 'download': True}
# The business system's page: the parts of Frappe 16 the covering reads (the router, the page on screen, the form, the workspace), drawn when a test says so.
ERP = """<!doctype html><title>x</title><style>.modal,.awesomplete ul[hidden]{display:none}.modal.show{display:block;position:fixed;inset:50px}</style>
<div class="main-section"><div id="body"></div></div><div id="alerts" style="position:fixed;right:0;bottom:0"></div><div class="modal">box</div><script>
window.DRAW=true;const pages={},body=document.getElementById('body');
const page=label=>pages[label]||(pages[label]=Object.assign(document.createElement('div'),{label,hidden:true}),body.append(pages[label]),pages[label]);
window.frappe={request:{ajax_count:0},workspaces:{home:{name:'Home'}},workspace:{_page:null},container:{page:null},router:{current_route:null,
 routes:{'salary-slip':{doctype:'Salary Slip'},item:{doctype:'Item'}},path_on_screen:()=>location.pathname.replace('/desk/setup/','/desk/')}};
window.draw=()=>{const at=frappe.router.current_route,label=at[0]==='Form'?at[1]:at[0]==='Workspaces'?'Workspaces':at.join('/'),p=page(label);if(frappe.container.page)frappe.container.page.hidden=true;p.hidden=false;frappe.container.page=p;
 if(at[0]==='Form'){const name=at.slice(2).join('/'),doc={name};window.cur_frm=p.frm={doctype:at[1],docname:name,doc,layout:{doc}};}if(at[0]==='Workspaces')frappe.workspace._page={name:at[1]};p.textContent=at.join(' ');};
window.go=()=>{const s=frappe.router.path_on_screen().split('/').slice(2).map(decodeURIComponent),r=frappe.router;r.current_route=frappe.workspaces[s[0]]?['Workspaces',frappe.workspaces[s[0]].name]:r.routes[s[0]]?(s[1]?['Form',r.routes[s[0]].doctype,...s.slice(1)]:['List',r.routes[s[0]].doctype,'List']):s;if(DRAW)draw();};
window.visit=p=>{history.pushState(null,'',p);go();};addEventListener('popstate',go);go();</script>"""
ENDED = 'The help has ended. Your screen is no longer shown.'
VIEWER = """export async function open(url,ticket,element,{onCovered,onEnded}){window.PICTURE={url,ticket,onCovered,onEnded,closed:0};element.textContent='picture';return{close(){window.PICTURE.closed++;}};}"""


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    setUpClass = classmethod(wc.InABrowser.setUpClass.__func__)
    tearDownClass = classmethod(wc.InABrowser.tearDownClass.__func__)
    base = wc.InABrowser.desk
    run_on = staticmethod(wc.InABrowser.run_on)
    said = wc.InABrowser.said

    def setUp(self):
        self.erp, self.calls, self.errors = {}, [], []
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def answers(self, name, says):
        """says: the ERP's answer, a function of the body, or a list of which one is used after the other (the last stays)."""
        def answer(body):
            self.calls.append((name.rsplit('.', 1)[-1], body))
            if isinstance(says, list):
                return says.pop(0) if len(says) > 1 else says[0]
            return says(body) if callable(says) else says
        self.erp[name] = answer

    def called(self, name):
        return [b for n, b in self.calls if n == name]

    def client(self, **over):
        return self.base(first=SUPPORT, **over)

    def notice(self, page):
        return page.locator('#ph-notice-text').inner_text().replace('\xa0', ' ') if page.locator('#ph-notice').is_visible() else ''

    def buttons(self, page):
        return page.locator('#ph-notice-acts button').all_inner_texts()

    def press(self, page, label):
        page.click('#ph-notice-acts >> text="%s"' % label)

    # ---- the place itself

    def test_newest_first_the_rest_counted_and_seen_in_the_list(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.answers', {'answers': [{'id': 'r1', 'host': 'one.example.net', 'state': 'refused', 'reason': 'Not for work'},
                                                           {'id': 'r2', 'host': 'tax.example.net', 'state': 'approved', 'reason': ''}]})
        self.answers('web_sites_api.seen', {'ok': True})
        page = self.client()
        self.assertEqual(self.notice(page), 'You can open tax.example.net now.')
        self.assertEqual(self.buttons(page), ['Open'])
        self.assertEqual(page.locator('#ph-notice-more').inner_text(), '+1')
        self.assertEqual(self.called('seen'), [])
        page.click('#ph-notice-open')
        self.assertEqual(page.locator('#ph-notices p').all_inner_texts(),
                         ['You can open tax.example.net now.', 'Your request for one.example.net was refused. Reason: Not for work'])
        self.assertTrue(page.locator('#ph-notices').is_visible())
        page.keyboard.press('Escape')
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), '', 'seen')
        self.assertEqual(sorted(b['id'] for b in self.called('seen')), ['r1', 'r2'])
        self.run_on(page, 61000)
        self.assertEqual(self.notice(page), '', 'and not told again')

    def test_an_approved_site_opens_from_its_message(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.answers', [{'answers': [{'id': 'r2', 'host': 'tax.example.net', 'state': 'approved', 'reason': ''}]}, {'answers': []}])
        page = self.client()
        self.press(page, 'Open')
        self.run_on(page, 1000)
        self.assertIn(['open', 'tax'], page.evaluate('WEB'))
        self.assertEqual(self.notice(page), '')

    def test_a_narrow_screen_and_many_applications(self):
        many = wc.APPS + [{'id': 'app%d' % i, 'name': 'App %d' % i, 'url': '/desk/a%d' % i, 'logo': 'x'} for i in range(30)]
        page = self.base(apps=many)
        self.status['incoming'] = [{'id': 'o1', 'from': {'alias': 'ravi'}, 'files': [{'name': 'a very long name of a plan for the site.pdf', 'size': 2048}]}]
        page.evaluate(wc.InABrowser.HELPER)
        self.run_on(page, 3000)
        page.evaluate("()=>{window.SIZED=0;addEventListener('resize',()=>{SIZED=innerWidth;});}")
        for width in (1920, 1000, 768, 600, 412, 360, 320):
            page.set_viewport_size({'width': width, 'height': 700})
            for _ in range(60):         # the browser's own event, in real time: the page's clock stands still
                if page.evaluate('SIZED') == width:
                    break
                page.wait_for_timeout(50)
            self.run_on(page, 1000)
            box = page.evaluate("""()=>{const r=id=>{const b=document.getElementById(id).getBoundingClientRect();return[b.left,b.right,b.top,b.bottom];};
return{notice:r('ph-notice'),apps:r('ph-apps'),user:r('ph-user'),top:r('ph-top'),home:r('ph-homeview'),text:document.getElementById('ph-notice-text').clientWidth,row:document.documentElement.classList.contains('ph-notice-row'),
accept:[...document.querySelectorAll('#ph-notice-acts button')].every(b=>{const x=b.getBoundingClientRect();return document.elementFromPoint(x.left+x.width/2,x.top+x.height/2)===b;})};}""")
            self.assertTrue(box['accept'], (width, 'its buttons can be pressed'))
            self.assertGreaterEqual(box['text'], 90, width)
            self.assertLessEqual(box['notice'][1], width + 1, width)
            self.assertLessEqual(box['user'][1], width + 1, (width, 'the person stays on the screen'))
            self.assertGreaterEqual(box['apps'][1] - box['apps'][0], 40, (width, 'the applications keep room'))
            self.assertLessEqual(box['notice'][3], box['top'][3], width)
            self.assertAlmostEqual(box['top'][3], box['home'][2], delta=1.5, msg='the applications start below the bar, %d' % width)
            if not box['row']:
                self.assertLessEqual(box['notice'][1], box['apps'][0], (width, 'nothing lies over the applications'))
        self.assertTrue(box['row'], 'a line of its own where there is no room')
        self.status['incoming'] = []
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate("document.getElementById('ph-top').offsetHeight"), 44, 'gone: the bar is as before')

    def test_no_message_stands_anywhere_else(self):
        self.assertNotIn('ph-saved', PAGE)
        self.assertNotIn('in your downloads', PAGE)

    # ---- outside websites

    def outside(self, page, event):
        page.evaluate('([e])=>{OUTSIDE(e);}', [event])
        self.run_on(page, 1000)

    def test_asking_for_a_site(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        states = {'': {'ok': False, 'error': 'no_reason'}, 'For the tender': {'ok': True, 'state': 'sent'}}
        self.answers('web_sites_api.ask', lambda b: {'ok': True, 'state': 'never'} if b['host'] == 'mail.example.org' else states[b['reason']])
        page = self.client()
        self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
        box = page.locator('#ph-web-ask')
        self.assertEqual(box.locator('p').inner_text(), 'This site is not on our list. Why do you need it?')
        self.assertEqual(box.locator('button').all_inner_texts(), ['Cancel', 'Ask'])
        self.assertTrue(page.locator('#ph-web-ask-go').is_disabled(), 'not without a reason')
        page.keyboard.type('For the tender')
        page.click('#ph-web-ask-go')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Sent to your administrator.', ['OK']))
        self.assertEqual(self.called('ask')[-1], {'host': 'tender.example.org', 'reason': 'For the tender'})
        self.press(page, 'OK')
        self.run_on(page, 3000)
        for _ in range(3):              # going back in the site: refused again without a click
            self.outside(page, {'type': 'blocked', 'host': 'tender.example.org'})
            self.run_on(page, 3000)
        self.assertFalse(box.is_visible(), 'the box does not open again and again')
        self.assertEqual((self.notice(page), self.buttons(page)), ('This site is not on our list. Why do you need it?', ['Cancel', 'Ask']))
        self.assertFalse(page.locator('#ph-notice-more').is_visible(), 'one message for one site')
        self.press(page, 'Ask')
        self.assertTrue(box.is_visible())
        page.click('#ph-web-ask-cancel')
        self.run_on(page, 3000)
        self.assertEqual([b for b in self.called('ask') if b['reason']], [{'host': 'tender.example.org', 'reason': 'For the tender'}], 'cancelled: nothing sent')
        self.outside(page, {'type': 'blocked', 'host': 'mail.example.org'})
        self.assertFalse(box.is_visible())
        self.assertEqual(self.notice(page), 'This site is not allowed.')

    def test_a_blocked_page_without_an_address(self):
        self.answers('web_sites_api.ask', {'ok': False, 'error': 'no_reason'})
        page = self.client()
        for _ in range(3):
            self.outside(page, {'type': 'blocked'})
        self.assertEqual(self.notice(page), 'This site is not allowed.')
        self.assertFalse(page.locator('#ph-notice-more').is_visible())
        self.assertEqual(self.called('ask'), [])

    def test_a_listed_site_opens_and_a_refused_one_never_goes_round_in_circles(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        opened = lambda: page.evaluate("WEB.filter(x=>x[0]==='open').length")
        self.outside(page, {'type': 'blocked', 'host': 'www.tax.example.net'})
        self.assertEqual(opened(), 1)
        for _ in range(5):       # the client still refuses it, although the ERP allows it
            self.outside(page, {'type': 'blocked', 'host': 'tax.example.net'})
            self.run_on(page, 3000)
        self.assertLessEqual(opened(), 2)

    def test_a_link_to_a_listed_site_opens_at_every_click(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        for count in (1, 2, 3):          # each time from an application, a moment after the one before
            page.evaluate("document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:'tax.example.net'})")
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), count)
        self.assertFalse(page.locator('#ph-say').is_visible())

    def test_a_click_right_after_another_question_is_not_lost(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'never'})
        page = self.client()
        page.evaluate("for(const host of['a.example.net','b.example.net'])OUTSIDE({type:'blocked',host})")
        self.run_on(page, 1000)
        page.evaluate("OUTSIDE({type:'blocked',host:'c.example.net'})")
        self.run_on(page, 1000)
        self.assertEqual([b['host'] for b in self.called('ask')], ['a.example.net', 'b.example.net', 'c.example.net'])

    def test_a_listed_site_opens_without_the_erps_answer(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', [{'ok': True, 'state': 'never'}, None])
        page = self.client()
        click = "h=>{document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:h});}"
        for host, opened in (('bad.tax.example.net', 0), ('bad.tax.example.net', 0), ('tax.example.net', 1), ('other.example.net', 1)):
            page.evaluate(click, host)
            self.run_on(page, 3000)
            self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), opened, host)
            if host.startswith('bad'):
                self.assertEqual(self.notice(page), 'This site is not allowed.')

    FRONT = """()=>[document.getElementById('ph-web').getAttribute('aria-current')==='page',
[...document.querySelectorAll('a[data-app-id][aria-current],#ph-home[aria-current]')].map(a=>a.dataset.appId||'home'),document.activeElement.tagName==='IFRAME'?document.activeElement.src.includes('/desk/setup'):false]"""

    def test_a_refused_web_window_leaves_the_application_that_shows_in_front(self):
        self.answers('web_sites_api.sites', {'sites': [SITE, dict(SITE, id='shop', hosts=['shop.example.net'], url='https://shop.example.net/')]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        opens = lambda host: page.evaluate("host=>OUTSIDE({type:'blocked',host})", host)
        for refusal in ("Promise.resolve({ok:false})", "Promise.reject(new Error('x'))"):
            page = self.client()
            page.evaluate("document.querySelector('[data-app-id=erpnext]').click();window.OPEN=EXTRA.web.open;EXTRA.web.open=()=>%s;0" % refusal)
            self.run_on(page, 1000)
            opens('tax.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT), [False, ['erpnext'], True], refusal)
            self.assertIn('The web browser did not open', self.notice(page))
            # it opens, and then another site is refused: the first one still shows
            page.evaluate('EXTRA.web.open=OPEN;0')
            opens('tax.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []])
            page.evaluate("EXTRA.web.open=()=>%s;0" % refusal)
            opens('shop.example.net')
            self.run_on(page, 2000)
            self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []], 'the first site still shows')
            page.close()

    def test_a_web_window_that_does_not_come_back_after_a_menu(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.client()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click();OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 2000)
        page.click('#ph-user')
        self.run_on(page, 1000)
        page.evaluate("EXTRA.web.show=()=>Promise.resolve({ok:false});0")
        page.keyboard.press('Escape')
        self.run_on(page, 2000)
        page.evaluate("document.getElementById('ph-user-menu').hidden=true")
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])

    def test_a_refused_web_window_on_the_thin_client(self):
        web = """window.thinclientWebToken='t';window.WEBNOW={show:404,shown:false};{const was=window.fetch;window.fetch=(u,o)=>{u=String(u);if(!u.includes(':8768'))return was(u,o);
const say=(status,x)=>Promise.resolve(new Response(JSON.stringify(x),{status,headers:{'Content-Type':'application/json'}}));if(u.endsWith('/web/show')){if(WEBNOW.show===200)WEBNOW.shown=true;return say(WEBNOW.show,WEBNOW.show===200?{ok:true}:{error:'unknown-site'});}
if(u.endsWith('/web/status'))return say(200,{available:true,open:WEBNOW.shown,shown:WEBNOW.shown,sites:[],unsaved:[]});return say(200,u.includes('/downloads')?[]:{ok:true});};}"""
        page = self.base(client=False, query='?thinclient=1', first=web)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        for _ in range(20):
            self.run_on(page, 1000)
            if page.locator('#ph-web').is_visible():
                break
        page.click('#ph-web')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [False, ['erpnext']])
        page.evaluate('WEBNOW.show=200')
        page.click('#ph-web')
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []])
        page.evaluate("WEBNOW.show=404;dispatchEvent(new Event('resize'))")
        self.run_on(page, 2000)
        self.assertEqual(page.evaluate(self.FRONT)[:2], [True, []], 'it still shows')

    def test_a_host_of_a_listed_site_that_is_never_allowed(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'never'})
        page = self.client()
        self.outside(page, {'type': 'blocked', 'host': 'bad.tax.example.net'})
        self.assertEqual(self.called('ask'), [{'host': 'bad.tax.example.net', 'reason': ''}])
        self.assertEqual(page.evaluate("WEB.filter(x=>x[0]==='open').length"), 0)
        self.assertEqual(self.notice(page), 'This site is not allowed.')

    def test_uploads_and_downloads(self):
        self.answers('web_sites_api.sites', {'sites': [SITE, dict(SITE, id='shop', download=False, hosts=['shop.example.net'])]})
        self.answers('web_sites_api.record', {'ok': True})
        page = self.client()
        self.outside(page, {'type': 'upload-off', 'site': 'tax'})
        self.assertEqual(page.inner_text('#ph-say-text'), 'You cannot upload files to this site. Ask your administrator if your work needs it.')
        page.click('#ph-say button')
        self.outside(page, {'type': 'uploaded', 'site': 'tax', 'name': 'a.pdf', 'size': 7})
        self.assertEqual(self.called('record')[-1], {'site': 'tax', 'direction': 'up', 'name': 'a.pdf', 'size': 7})
        self.assertEqual(self.notice(page), '', 'nobody is told that the site received it')
        page.evaluate("OUTSIDE({type:'download',site:'tax',name:'Plan.pdf',blob:new Blob(['1234'])})")
        self.run_on(page, 3000)
        self.assertEqual(self.notice(page), 'Saved to Drive → Downloads: Plan.pdf')
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        self.assertEqual(drive.evaluate('GAVE'), [['Plan.pdf', 4]])
        self.assertEqual(self.called('record')[-1]['sha256'], '03ac674216f3e15c761ee1a5e255f067953623c8b388b4459e13f978d7c846f4')
        self.run_on(page, 7000)
        self.assertEqual(self.notice(page), '', 'goes by itself')
        page.evaluate("OUTSIDE({type:'download',site:'shop',name:'No.pdf',blob:new Blob(['1'])})")
        self.run_on(page, 3000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'You cannot download files from this site. Ask your administrator if your work needs it.')
        self.assertEqual(len(drive.evaluate('GAVE')), 1, 'a file from a site whose tick is off is not kept')

    def test_downloads_of_our_own_applications(self):
        page = self.client()
        down = lambda d: page.evaluate('d=>ON.download(Object.assign(d,d.text?{blob:new Blob([d.text])}:{}))', d)
        down({'name': 'In Drive.pdf', 'from': 'https://drive.example.com/dav/spaces/a/In%20Drive.pdf', 'text': 'x'})
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), '')
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        drive.evaluate("DRIVE_SAYS={ok:false,reason:'infected'}")
        down({'name': 'Bad.pdf', 'from': 'https://mail.example.com/download/1', 'text': 'bad'})
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), 'This file had a virus and was not saved.')
        self.assertEqual(self.buttons(page), ['×'], 'until closed')
        self.run_on(page, 9000)
        self.assertEqual(self.notice(page), 'This file had a virus and was not saved.')
        page.click('#ph-notice-acts button')
        self.assertEqual(self.notice(page), '')
        down({'name': 'x.exe', 'blocked': True})
        self.assertEqual(self.notice(page), 'This file was blocked. This kind of file is not allowed.')
        self.assertEqual(self.buttons(page), ['Close'])
        self.assertEqual(len(drive.evaluate('GAVE')), 1)

    def test_a_download_drive_does_not_take_is_asked_about_at_the_sign_out(self):
        page = self.client()
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        drive.evaluate("DRIVE_SAYS={ok:false,reason:'save-500'}")
        page.evaluate("ON.download({name:'Pay.pdf',from:'https://erp.example.com/x',blob:new Blob(['1'])})")
        self.run_on(page, 7000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [['Drive']], 'the program asks on Quit')
        page.click('#ph-user')
        page.click('#ph-signout')
        self.run_on(page, 17000)
        self.assertTrue(page.locator('#ph-web-leave').is_visible())
        self.assertIn('Pay.pdf', page.inner_text('#ph-web-leave-files'))
        self.assertEqual(self.out, [])

    # ---- links

    def test_a_link_for_no_application_and_one_that_waits(self):
        page = self.client()
        page.evaluate("ON['open-link']({site:'https://other.example.com',path:'/x'})")
        self.assertEqual(page.inner_text('#ph-say-text'), 'You do not have the app for this link. Nothing was opened.')
        page.click('#ph-say button')
        next(f for f in page.frames if 'mail.example' in f.url).evaluate("document.title='dirty'")
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("ON['open-link']({site:'https://mail.example.com',path:'/mail/folder/sent'})")
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This link opens when your work in Mail is saved.')
        page.click('#ph-say button')
        self.run_on(page, 6000)
        self.assertFalse(page.locator('#ph-say').is_visible(), 'said once')

    def test_an_address_for_no_application(self):
        page = self.base(client=False, query='#open:/desk/x', apps=wc.APPS[1:])
        self.assertEqual(page.inner_text('#ph-say-text'), 'You do not have the app for this link. Nothing was opened.')
        page = self.base(client=False, query='#drive')
        self.assertFalse(page.locator('#ph-say').is_visible())

    # ---- help: the person

    REQUEST = {'id': 'HR-1', 'kind': 'work', 'state': 'waiting', 'helper': None, 'asked_at': '2026-12-26 10:00:00', 'reason': '', 'attempt': 0, 'remind': False}

    def person(self, page_of=None, **over):
        """A person whose request is `self.mine`."""
        self.mine = None
        self.answers('support_help.api.mine', lambda b: {'request': self.mine})
        self.answers('support_help.api.ask', self.took)
        for name in ('cancel', 'keep_waiting', 'end'):
            self.answers('support_help.api.' + name, {'ok': True})
        self.answers('support_help.api.may_show', lambda b: {'ok': True, 'show': '/desk/setup' in b['route']})
        return (page_of or self.client)(**over)

    def took(self, body):
        self.mine = dict(self.REQUEST, kind=body['kind'])
        return {'ok': True, 'id': 'HR-1'}

    def ask(self, page, label='Help with my work'):
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-user-menu button.ph-row:visible').first.inner_text(), 'Get help')
        page.click('#ph-help-open')
        self.assertEqual(page.inner_text('#ph-help-text'), 'What do you need help with?')
        self.assertEqual(page.locator('#ph-help button').all_inner_texts(), ['Help with my work', 'Problem with the computer', 'Cancel'])
        page.click('#ph-help >> text=%s' % label)
        self.run_on(page, 1000)

    def test_a_request_and_its_messages(self):
        page = self.person()
        self.ask(page, 'Problem with the computer')
        self.assertEqual(self.called('ask'), [{'kind': 'computer'}])
        self.assertEqual((self.notice(page), self.buttons(page)), ('You asked for help. Waiting for someone to answer.', ['Cancel request']))
        self.mine = dict(self.mine, remind=True)
        self.run_on(page, 6000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Nobody has answered yet.', ['Keep waiting', 'Cancel request']))
        self.mine = dict(self.mine, remind=False)
        self.press(page, 'Keep waiting')
        self.run_on(page, 4000)
        self.assertEqual(self.notice(page), 'You asked for help. Waiting for someone to answer.')
        self.assertEqual(self.called('keep_waiting'), [{'id': 'HR-1'}])
        self.press(page, 'Cancel request')
        self.mine = None
        self.run_on(page, 4000)
        self.assertEqual((self.notice(page), self.called('cancel')), ('', [{'id': 'HR-1'}]))

    def test_a_refusal(self):
        page = self.person()
        self.answers('support_help.api.ask', {'ok': False, 'code': 'device_unknown'})
        self.ask(page)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.')

    def viewed(self, page):
        self.ask(page)
        self.mine = dict(self.mine, state='taken', helper='Ravi', attempt=1)
        self.run_on(page, 5000)
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1'], 'handed to the client once')
        self.assertEqual(self.notice(page), '', 'the page itself never says that somebody looks')
        self.assertEqual(page.evaluate('COVERS'), [])
        self.mine = dict(self.mine, state='allowed')
        page.evaluate("VIEW({type:'state',state:'allowed',helper:'Ravi'})")
        self.run_on(page, 2000)

    def test_what_is_covered(self):
        page = self.person(own=ERP)
        whole = [[0, 44, 1280, 756]]
        self.viewed(page)
        covers = lambda: page.evaluate('COVERS')
        self.assertEqual([c['boxes'] for c in covers()], [whole], 'Home has mail and chat: covered, without asking')
        self.assertEqual(self.called('may_show'), [])
        page.evaluate("COVERS.length=0;document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        self.assertEqual(self.called('may_show')[-1], {'id': 'HR-1', 'app': 'erpnext', 'route': '/desk/setup/home'})
        self.assertTrue(covers()[0]['all'], 'all first')
        self.assertEqual((covers()[-1]['all'], covers()[-1]['boxes']), (False, []), 'then only what the helper may see')
        self.assertEqual([c['seq'] for c in covers()], sorted(c['seq'] for c in covers()))
        # another page of the same application, through its own router: not painted before the cover
        page.evaluate('COVERS.length=0;OK=false')
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        erp.evaluate("history.pushState(null,'','/desk/salary-slip/1')")
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('ph-view-hold')&&getComputedStyle(document.getElementById('ph-frames')).opacity==='0'"))
        self.assertTrue(covers()[0]['all'])

    def test_a_page_the_helper_may_not_see_a_menu_and_a_message(self):
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        page.evaluate('COVERS.length=0')
        erp.evaluate("visit('/desk/salary-slip/1')")
        self.covers(page, want=self.WHOLE)
        covers = lambda: page.evaluate('COVERS.splice(0)')
        got = covers()
        self.assertEqual((got[0]['all'], got[-1]['boxes']), (True, [[0, 44, 1280, 756]]))
        erp.evaluate("visit('/desk/setup/home')")
        self.covers(page, want=[])
        self.assertEqual(covers()[-1]['boxes'], [])
        page.evaluate("ON.download({name:'x.exe',blocked:true})")      # a message: it could name something
        self.covers(page)
        page.wait_for_timeout(200)
        for _ in range(30):
            if page.evaluate('!COVERS[COVERS.length-1].all&&COVERS[COVERS.length-1].boxes.length===1'):
                break
            self.run_on(page, 1000)
        got = covers()
        self.assertTrue(got[0]['all'])
        box = page.evaluate("(()=>{const r=document.getElementById('ph-notice').getBoundingClientRect();return[Math.floor(r.left),Math.floor(r.top)];})()")
        self.assertEqual([b[:2] for b in got[-1]['boxes']], [box])
        self.press(page, 'Close')
        self.covers(page, want=[])
        covers()
        page.click('#ph-user')          # the person's menu names nobody else
        self.run_on(page, 2000)
        self.assertEqual([c['boxes'] for c in covers() if not c['all']][-1:], [] )
        page.keyboard.press('Escape')
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.covers(page, want=[[0, 44, 1280, 756], [0, 44, 1280, 34]])
        self.assertEqual(covers()[-1]['boxes'], [[0, 44, 1280, 756], [0, 44, 1280, 34]], 'Drive with its tab row, never asked')
        self.assertFalse([b for b in self.called('may_show') if b['app'] != 'erpnext'])

    WHOLE = [[0, 44, 1280, 756]]

    def erp_shown(self, page):
        """The helper sees the business system's first page; the ERP allows everything but pay."""
        self.answers('support_help.api.may_show', lambda b: {'ok': True, 'show': 'salary' not in b['route']})
        self.viewed(page)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.assertEqual(self.covers(page, 3000, want=[]), [])
        return next(f for f in page.frames if '/desk/setup' in f.url)

    def before_painted(self, page, erp, change):
        """In the same turn as the change, so before the browser can paint it: the page is held and all of the picture is asked to be covered."""
        page.evaluate('COVERS.length=0')
        self.assertEqual(erp.evaluate("async()=>{%s;for(let i=0;i<20;i++)await null;return parent.COVERS.slice(0,1).map(c=>[c.held,c.all]);}" % change), [[True, True]], change)

    def covers(self, page, ms=2000, want=None):
        """What the picture is covered with after ms (True: all of it). Watching the page is real time, the clock is not: a busy
        computer gets up to 30 seconds of the clock more until it is what the test waits for."""
        for _ in range(4):
            self.run_on(page, ms // 4)
            page.wait_for_timeout(30)
        for _ in range(30):
            last = page.evaluate('COVERS[COVERS.length-1]')
            got = last and (last['all'] or last['boxes'])
            if want is None or got == want:
                break
            self.run_on(page, 1000)
            page.wait_for_timeout(30)
        return got

    def test_the_page_before_stays_covered_until_the_new_one_is_drawn(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        erp.evaluate("visit('/desk/salary-slip/1')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        # the address is the allowed one at once; the pay slip stays on the screen until the record has come
        erp.evaluate("DRAW=false;visit('/desk/item/A')")
        asked = len(self.called('may_show'))
        self.assertEqual(self.covers(page, 8000, want=self.WHOLE), self.WHOLE)
        self.assertEqual(len(self.called('may_show')), asked, 'not even asked')
        # Frappe names the new record in the form before the fields are drawn
        erp.evaluate("frappe.router.current_route=['Form','Item','A'];draw();cur_frm.layout.doc={name:'B'}")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        erp.evaluate("draw();frappe.request.ajax_count=1")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, 'still loading')
        erp.evaluate("frappe.request.ajax_count=0")
        self.assertEqual(self.covers(page, want=[]), [])
        # another page on the screen under the same address
        self.before_painted(page, erp, "frappe.container.page={label:'Salary Slip',getClientRects:()=>[1]};document.getElementById('body').append('x')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)
        erp.evaluate("draw()")
        self.assertEqual(self.covers(page, want=[]), [])
        erp.evaluate("window.frappe=undefined")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, 'cannot be read: covered')

    def test_a_page_with_a_part_that_is_not_known_stays_covered(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        for path, seen in (('/desk/item', []), ('/desk/print/Item/A', self.WHOLE), ('/desk/leaderboard', []), ('/received-file', self.WHOLE)):
            erp.evaluate("p=>visit(p)", path)
            self.assertEqual(self.covers(page, want=seen), seen, path)

    def test_what_opens_over_the_erp_page_covers_it(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        for opens, closes in (("document.querySelector('.modal').classList.add('show')", "document.querySelector('.modal').classList.remove('show')"),
                              ("document.getElementById('body').insertAdjacentHTML('beforeend','<div class=awesomplete><ul role=listbox><li>Asha</li></ul></div>')", "document.querySelector('.awesomplete ul').hidden=true"),
                              ("document.getElementById('alerts').innerHTML='<p>Asha was paid</p>'", "document.getElementById('alerts').innerHTML=''"),
                              ("document.body.insertAdjacentHTML('beforeend','<div id=new style=position:fixed;top:9px>a mail</div>')", "document.getElementById('new').remove()"),
                              ("document.body.insertAdjacentHTML('beforeend','<dialog id=d>x</dialog>');document.getElementById('d').showModal()", "document.getElementById('d').close()")):
            self.before_painted(page, erp, opens)
            self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, opens)
            erp.evaluate(closes)
            self.assertEqual(self.covers(page, want=[]), [], closes)
        # closed by a style only, nothing in the page's text changes: seen by looking again
        erp.evaluate("document.head.insertAdjacentHTML('beforeend','<style id=s>.modal{display:block!important}</style>')")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE)

    def test_our_own_bar_on_a_narrow_window_names_nothing(self):
        page = self.person(own=ERP)
        erp = self.erp_shown(page)
        erp.evaluate("document.body.insertAdjacentHTML('beforeend','<nav class=uf-bottom-bar style=position:fixed;bottom:0>Menu</nav>')")
        self.assertEqual(self.covers(page, want=[]), [])

    def test_a_page_made_bigger_by_two_fingers_is_covered(self):
        page = self.person(own=ERP)
        self.erp_shown(page)
        cdp = page.context.new_cdp_session(page)
        page.evaluate('COVERS.length=0')   # before: the page may cover itself at once, and says it only once
        cdp.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 2})
        for _ in range(50):
            if page.evaluate('visualViewport.scale') == 2:
                break
            page.wait_for_timeout(50)
        self.assertEqual(page.evaluate('visualViewport.scale'), 2)
        page.evaluate("visualViewport.dispatchEvent(new Event('resize'))")
        self.assertIs(self.covers(page), True)
        cdp.send('Emulation.setPageScaleFactor', {'pageScaleFactor': 1})
        page.wait_for_timeout(300)
        self.assertEqual(self.covers(page, want=[]), [])

    ORDER = """()=>{window.ORDER=[];const was=EXTRA.support.close;EXTRA.support.close=()=>{ORDER.push('close, held: '+document.documentElement.classList.contains('ph-view-hold'));return was();};
new MutationObserver(l=>ORDER.push(document.documentElement.classList.contains('ph-view-hold')?'held':'free')).observe(document.documentElement,{attributes:true,attributeFilter:['class']});}"""

    def test_the_view_is_closed_before_the_page_is_free_again(self):
        page = self.person(own=ERP)
        self.erp_shown(page)
        page.evaluate(self.ORDER)
        page.evaluate("OK=false;document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 3000)
        order = page.evaluate('ORDER')
        self.assertEqual([x for x in order if x != 'held'], ['close, held: true', 'free'])

    def test_an_end_only_the_erp_knows_closes_the_view(self):
        for says in (lambda: dict(self.mine, state='ended', reason='time_limit'), lambda: None, lambda: dict(self.mine, id='HR-2', state='waiting')):
            page = self.person(own=ERP)
            self.erp_shown(page)
            self.mine = says()
            self.run_on(page, 6000)
            self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close'])
            before = page.evaluate('COVERS.length')
            page.evaluate("document.querySelector('[data-app-id=drive]').click()")
            self.run_on(page, 1000)
            self.assertEqual(page.evaluate('COVERS.length'), before, 'and only then covers no more')
            page.close()

    def test_the_answer_to_our_own_close_does_not_end_the_next_attempt(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')     # only the ERP says so: this page closes the view
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 5000)
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close', 'HR-1'])
        page.evaluate("VIEW({type:'ended',reason:'ended_person'})")   # the answer to the close, late
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close', 'HR-1', 'HR-1'], 'a device still busy with the old one took no notice: handed over once more')
        for _ in range(3):
            page.evaluate("VIEW({type:'state',state:'taken',helper:'Ravi'})")
            self.run_on(page, 3000)
        self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 3, 'and only once')
        self.mine = dict(self.mine, state='allowed')
        page.evaluate("COVERS.length=0;VIEW({type:'state',state:'allowed',helper:'Ravi'})")
        self.assertEqual(self.covers(page, want=self.WHOLE), self.WHOLE, 'the next attempt is covered as the first')
        page.evaluate("VIEW({type:'ended',reason:'time_limit'})")     # a real end is one
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), page.evaluate('OPENED_VIEWS').count('close')), (ENDED, 2))

    def test_a_new_attempt_that_is_over_already_is_not_handed_over_again(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='ended', reason='declined')  # the person said no; the device's word and the ERP's come together
        page.evaluate("VIEW({type:'ended',reason:'declined'})")
        self.run_on(page, 6000)
        self.assertEqual(page.evaluate('OPENED_VIEWS').count('HR-1'), 2)

    def test_the_web_window_is_not_shown_when_the_person_went_on_meanwhile(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.person(own=ERP)
        self.erp_shown(page)
        page.evaluate("WEB.length=0;window.HELD=[];EXTRA.support.cover=m=>{COVERS.push(m);return new Promise(f=>HELD.push(()=>f({ok:true})));};0")
        page.evaluate("OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.run_on(page, 1000)
        self.assertEqual(page.evaluate('HELD.length'), 1, 'waits for the cover')
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        page.evaluate("HELD.splice(0).forEach(f=>f())")
        self.run_on(page, 1000)
        self.assertNotIn('open', [x[0] for x in page.evaluate('WEB')])

    def test_the_web_window_waits_for_the_cover(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', {'ok': True, 'state': 'allowed'})
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.covers(page, 3000, want=[])
        page.evaluate("COVERS.length=0;WEB.length=0;OUTSIDE({type:'blocked',host:'tax.example.net'})")
        self.covers(page, want=self.WHOLE)
        self.assertIn(['open', 'tax'], page.evaluate('WEB'))
        got = page.evaluate('COVERS')
        self.assertEqual((got[0]['all'], got[-1]['boxes']), (True, [[0, 44, 1280, 756]]))

    def test_without_the_clients_ok_the_view_ends_and_the_work_goes_on(self):
        page = self.person(own=ERP)
        self.viewed(page)
        page.evaluate("OK=false;document.querySelector('[data-app-id=erpnext]').click()")
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('ph-view-hold')"))
        self.run_on(page, 3000)
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('ph-view-hold')"))
        self.assertEqual(page.evaluate('OPENED_VIEWS'), ['HR-1', 'close'])
        self.assertEqual(self.called('end'), [{'id': 'HR-1'}])
        self.assertEqual(self.notice(page), ENDED)

    def test_how_it_ends(self):
        for reason, text, labels in (('ended_helper', ENDED, ['×']), ('time_limit', ENDED, ['×']),
                                     ('lost', 'The connection was lost. Your screen is no longer shown.', ['Ask again']), ('signed_out', '', [])):
            page = self.person()
            self.viewed(page)
            self.mine = dict(self.mine, state='ended', reason=reason)
            page.evaluate("VIEW({type:'ended',reason:'%s'})" % reason)
            self.run_on(page, 6000)
            self.assertEqual((self.notice(page), self.buttons(page)), (text, labels), reason)
            page.close()
        page = self.person()                    # declined: nothing was shown, nothing is said
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        self.run_on(page, 5000)
        self.mine = dict(self.mine, state='ended', reason='declined')
        self.run_on(page, 5000)
        self.assertEqual(self.notice(page), '')

    def test_a_helper_asks_again_after_a_lost_connection(self):
        page = self.person()
        self.viewed(page)
        self.mine = dict(self.mine, state='ended', reason='lost')
        page.evaluate("VIEW({type:'ended',reason:'lost'})")
        self.run_on(page, 1000)
        self.mine = dict(self.mine, state='taken', reason='', attempt=2)
        self.run_on(page, 6000)
        self.assertEqual([x for x in page.evaluate('OPENED_VIEWS') if x != 'close'], ['HR-1', 'HR-1'], 'the person is asked anew, once, within seconds')
        self.assertEqual(self.notice(page), '')
        page.evaluate("VIEW({type:'ended',reason:'no_answer'})")
        self.mine = dict(self.mine, reason='no_answer')
        self.run_on(page, 6000)
        self.assertEqual(len([x for x in page.evaluate('OPENED_VIEWS') if x != 'close']), 2)
        self.run_on(page, 500000)                                     # eight minutes later the helper lets go
        self.mine = dict(self.mine, state='waiting', reason='')
        self.run_on(page, 6000)
        self.assertEqual(self.notice(page), 'You asked for help. Waiting for someone to answer.')

    THIN = """window.POSTED=[];window.ANSWERS=true;addEventListener('message',e=>{const d=e.data;if(!d||d.source!=='desk'||!['support-open','cover','support-close'].includes(d.type))return;POSTED.push(d);
if(ANSWERS&&d.type==='cover')postMessage({source:'thinclient',type:'cover-ok',seq:d.seq},location.origin);});"""

    def thin(self, can, **over):
        page = self.base(client=False, first=self.THIN, **{'query': '?thinclient=1', **over})
        page.evaluate("can=>{window.thinclientInfo={tc_desk:'',tc_version:'v1.60',can};dispatchEvent(new Event('thinclient-info'));}", can)
        self.run_on(page, 1000)
        return page

    def test_the_thin_client(self):
        page = self.person(lambda **o: self.thin(['lock', 'support'], **o))
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        self.run_on(page, 5000)
        self.assertEqual(page.evaluate('POSTED'), [{'source': 'desk', 'type': 'support-open', 'view': 'HR-1'}])
        page.evaluate("postMessage({source:'thinclient',type:'support-state',state:'allowed',helper:'Ravi'},location.origin)")
        self.run_on(page, 2000)
        self.assertEqual([(d['type'], len(d.get('boxes', []))) for d in page.evaluate('POSTED')][1:], [('cover', 1)])
        page.evaluate("postMessage({source:'thinclient',type:'support-ended',reason:'ended_person'},location.origin)")
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), ENDED)

    def test_an_older_thin_client_offers_no_help_and_one_that_says_nothing_promises_nothing(self):
        page = self.person(lambda **o: self.thin(['lock'], **o))
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())
        self.assertEqual(self.called('mine'), [])
        page.close()
        page = self.person(lambda **o: self.thin(['support'], **o))
        self.ask(page)
        self.mine = dict(self.mine, state='taken')
        self.run_on(page, 40000)
        self.assertEqual(self.notice(page), '')
        self.mine = dict(self.mine, state='ended', reason='no_answer')
        self.run_on(page, 5000)
        self.assertEqual(self.notice(page), '')

    # ---- help: the helper, in a plain browser

    def helper(self, viewer=None, **over):
        self.list = [{'id': 'HR-7', 'name': 'Priya', 'kind': 'work', 'state': 'waiting', 'mine': False, 'reason': ''}]
        self.answers('support_help.api.list', lambda b: {'requests': self.list})
        self.answers('support_help.api.take', lambda b: self.row(state='taken', mine=True, reason='') or {'ok': True})
        self.answers('support_help.api.drop', lambda b: self.row(state='waiting', mine=False, reason='') or {'ok': True})
        self.answers('support_help.api.end', {'ok': True})
        self.answers('support_help.api.viewer', viewer or self.READY)
        page = self.base(client=False, **over)
        page.route('**/support_help/viewer.js', lambda r: r.fulfill(status=200, content_type='text/javascript', body=VIEWER))
        self.run_on(page, 1000)
        return page

    def row(self, **over):
        self.list = [dict(self.list[0], **over)]

    READY = {'ok': True, 'url': 'wss://erp.example.com/support-relay/' + RELAY_PASS, 'ticket': 't1'}

    def picture(self, page):
        """The view is allowed: until the stand-in for the picture is there (it loads in real time)."""
        self.row(state='allowed')
        for _ in range(40):
            self.run_on(page, 500)
            if page.evaluate("typeof PICTURE!=='undefined'"):
                return
            page.wait_for_timeout(50)
        self.fail('no picture')

    def test_a_helper_looks(self):
        page = self.helper()
        self.assertEqual((self.notice(page), self.buttons(page)), ('Priya is seeking help with their work.', ['Help']))
        self.press(page, 'Help')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Waiting for Priya to allow it.', ['Cancel']))
        self.assertEqual(self.called('viewer'), [], 'no ticket before the person allowed it')
        self.picture(page)
        self.assertEqual((self.called('take'), len(self.called('viewer'))), ([{'id': 'HR-7'}], 1))
        self.assertTrue(page.locator('#ph-help-view').is_visible())
        self.assertEqual(page.inner_text('#ph-help-who'), "You are seeing Priya's window. You can only look, not click or type.")
        self.assertEqual(page.evaluate('[PICTURE.url,PICTURE.ticket]'), [self.READY['url'], 't1'])
        page.evaluate("PICTURE.onCovered('part')")
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-help-covered'), "You don't have access to this page, so it is covered.")
        page.evaluate("PICTURE.onCovered('none')")
        self.assertFalse(page.locator('#ph-help-covered').is_visible())
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.assertFalse(page.locator('#ph-help-view').is_visible())
        self.assertEqual((self.notice(page), self.buttons(page)), ("You are seeing Priya's window. You can only look, not click or type.", ['End']))
        page.click('#ph-notice-open')
        page.click('#ph-notices .ph-n-go')
        self.assertTrue(page.locator('#ph-help-view').is_visible())
        self.list = []
        page.click('#ph-help-end')
        self.run_on(page, 1000)
        self.assertEqual((self.notice(page), self.called('end'), page.evaluate('PICTURE.closed')), ('The help has ended.', [{'id': 'HR-7'}], 1))
        self.assertFalse(page.locator('#ph-help-view').is_visible())

    def test_no_answer_and_declined(self):
        page = self.helper()
        self.press(page, 'Help')
        self.row(reason='no_answer')
        self.run_on(page, 3000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Priya did not answer.', ['Ask again', 'Close']))
        self.press(page, 'Ask again')
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        self.assertEqual((len(self.called('take')), self.called('drop')), (2, []), 'the same helper asks again; nobody else gets it')
        self.row(state='ended', reason='declined')
        self.run_on(page, 3000)
        self.assertEqual((self.notice(page), self.buttons(page)), ("Priya declined. You can't see their screen.", ['×']))

    def test_cancelled_by_the_helper_goes_back_to_the_others(self):
        page = self.helper()
        self.press(page, 'Help')
        self.press(page, 'Cancel')
        self.run_on(page, 1000)
        self.assertEqual(self.called('drop'), [{'id': 'HR-7'}])
        self.assertEqual(self.notice(page), 'Priya is seeking help with their work.')

    def test_lost_and_asked_again(self):
        page = self.helper()
        self.press(page, 'Help')
        self.picture(page)
        page.evaluate("PICTURE.onEnded('lost')")
        self.assertEqual((self.notice(page), self.buttons(page)), ('The connection was lost.', ['Ask again', 'Close']))
        late = [{'ok': False, 'code': 'not_allowed'}, {'ok': True}]
        self.answers('support_help.api.take', late)          # the ERP hears of the loss a moment later
        self.press(page, 'Ask again')
        self.row(state='taken')
        self.run_on(page, 5000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')

    def test_a_reload_while_the_person_is_asked_goes_on_in_this_tab_only(self):
        page = self.helper()
        self.press(page, 'Help')
        self.run_on(page, 1000)
        page.reload()
        self.run_on(page, 8000)
        self.assertEqual(self.notice(page), 'Waiting for Priya to allow it.')
        page.evaluate("sessionStorage.removeItem('cloud-desk-help')")
        page.reload()
        self.run_on(page, 8000)
        self.assertEqual(self.notice(page), '', 'another tab leaves it alone')

    def test_another_helper_was_faster_and_a_cancelled_request(self):
        page = self.helper(self.READY)
        self.list = [dict(self.list[0], state='taken_by_other')]
        self.run_on(page, 21000)
        self.assertIn(self.notice(page), ('Someone else is already helping Priya.', ''))
        self.run_on(page, 7000)
        self.assertEqual(self.notice(page), '')
        self.list = [{'id': 'HR-8', 'name': 'Asha', 'kind': 'computer', 'state': 'waiting'}]
        self.run_on(page, 21000)
        self.assertEqual(self.notice(page), 'Asha is seeking help with their computer.')
        self.list = []
        self.run_on(page, 21000)
        self.assertEqual(self.notice(page), '')

    def test_a_picture_from_another_address_is_never_opened(self):
        page = self.helper(dict(self.READY, url='wss://evil.example.net/support-relay/' + RELAY_PASS))
        self.press(page, 'Help')
        self.row(state='allowed')
        self.run_on(page, 4000)
        self.assertEqual(page.evaluate('typeof PICTURE'), 'undefined')
        self.assertEqual((self.notice(page), self.buttons(page)), ('The connection was lost.', ['Close']))
        self.assertEqual(self.called('end'), [{'id': 'HR-7'}], 'the person is not left looked at')

    def test_the_put_away_windows_client_is_told_someone_seeks_help(self):
        self.answers('support_help.api.list', {'requests': [{'id': 'HR-7', 'name': 'Priya', 'kind': 'work', 'state': 'waiting'}]})
        page = self.client()
        self.assertIn(['help', 1], self.said(page, 'notify'))

    # ---- the archive, in "Add a file from Drive"

    def test_the_archives_notes(self):
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('file_archive.api.state', {'ok': True, 'files': {'f1': {'state': 'archived', 'until': None}, 'f2': {'state': 'coming', 'until': None}, 'f3': {'state': 'here', 'until': None}}})
        self.answers('file_archive.api.ask', {'ok': True, 'state': 'asked'})
        self.answers('file_archive.api.news', [{'ok': True, 'news': [{'id': 'm1', 'kind': 'drive', 'file': 'x!1', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14 00:00:00', 'open': '/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'}]}, {'ok': True, 'news': []}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.client()
        self.assertEqual((self.notice(page), self.buttons(page)), ('Old.pdf is back from the archive. You can open it until 14 March.', ['Open']))
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        next(f for f in page.frames if 'drive.example' in f.url).evaluate("""addEventListener('message',e=>{if(e.data&&e.data.type==='web-files')parent.postMessage({source:'cloud-session',type:'web-files',id:e.data.id,ok:true,
items:['f1','f2','f3',''].map((id,i)=>({id,name:'Plan'+i+'.pdf',folder:false,size:2048,space:'s',path:'Plan'+i+'.pdf'}))},'https://erp.example.com');})""")
        page.evaluate("OUTSIDE({type:'tabs',tabs:[1]})")
        self.run_on(page, 2000)
        page.evaluate("document.getElementById('ph-web-add').click()")
        self.run_on(page, 2000)
        rows = lambda: [' '.join(x.split()) for x in page.locator('#ph-web-pick-list').inner_text().split('Plan')[1:]]
        self.assertEqual(rows(), ['0.pdf In the archive Ask for it', '1.pdf Coming from the archive', '2.pdf 2 KB', '3.pdf 2 KB'])
        page.click('#ph-web-pick-list >> text=Ask for it')
        self.run_on(page, 1000)
        self.assertEqual(page.inner_text('#ph-say-text'), 'Plan0.pdf is in the archive. It will be here within 24 hours. We will tell you.')
        self.assertEqual(rows()[0], '0.pdf Coming from the archive')
        self.assertEqual(self.called('ask')[-1], {'kind': 'drive', 'id': 'f1'})

    def test_a_file_back_from_the_archive_opens(self):
        came = {'id': 'm1', 'kind': 'links', 'file': 'KMF-1', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14', 'open': '/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'}
        self.answers('file_archive.api.news', [{'ok': True, 'news': [came]}, {'ok': True, 'news': []}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.client()
        self.press(page, 'Open')
        for _ in range(20):
            self.run_on(page, 1000)
            if page.evaluate("getComputedStyle(document.getElementById('ph-frames')).display!=='none'&&location.hash.includes('erpnext')"):
                break
            page.wait_for_timeout(100)
        # the stand-in answers with a page, not with a file: it is shown, not lost
        self.assertIn('https://erp.example.com/received-file?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', [f.url for f in page.frames])
        self.assertEqual(self.called('seen'), [{'id': 'm1'}])

    FILE = '/received-file?id=' + 'a' * 43

    def file_shown(self, page):
        """The page of the file stands in the business system's place."""
        for _ in range(20):
            self.run_on(page, 1000)
            if page.evaluate("()=>{const f=document.querySelector('#ph-frames iframe[name=place-holder-erpnext]');try{return!!f&&!f.hidden&&f.contentWindow.location.href.includes('/received-file');}catch(_){return false;}}"):
                return True
            page.wait_for_timeout(100)
        return False

    def test_a_link_to_a_file_from_a_mail_in_the_windows_client(self):
        page = self.client()
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        self.assertTrue(self.file_shown(page))       # the stand-in answers with a page
        self.assertEqual(self.notice(page), '')
        page.close()
        page = self.client()                         # with a file (204: nothing is shown, as with a download) the mail stays
        page.route('**/received-file**', lambda route: route.fulfill(status=204, body=''))
        page.evaluate("document.querySelector('[data-status=mail]').click()")
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        self.run_on(page, 3000)
        self.assertEqual(page.evaluate("document.querySelector('[data-status][aria-current]').dataset.status"), 'mail')
        self.assertEqual(self.notice(page), '')

    def test_unsaved_work_is_not_lost_to_a_file_from_a_mail(self):
        page = self.client(own="""<!doctype html><title>x</title><script>window.__cloudSessionGuard=true;window.DIRTY=true;addEventListener('message',e=>{if(e.data&&e.data.type==='unsaved?')parent.postMessage({source:'cloud-session',type:'unsaved',value:DIRTY},'*');});
parent.postMessage({source:'cloud-session',type:'ready'},'*');</script>""")
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.run_on(page, 2000)
        page.wait_for_timeout(200)
        erp = next(f for f in page.frames if '/desk/setup' in f.url)
        page.evaluate("path=>ON['open-link']({path})", self.FILE)
        for _ in range(20):
            self.run_on(page, 1000)
            if page.locator('#ph-say').is_visible():
                break
            page.wait_for_timeout(100)
        self.assertEqual(page.inner_text('#ph-say-text'), 'This link opens when your work in ERP is saved.')
        self.assertIn('/desk/setup', erp.url)
        erp.evaluate('window.DIRTY=false')
        self.assertTrue(self.file_shown(page))

    def test_a_link_to_a_file_on_a_thin_client(self):
        """Its extension hands over only the Desk's own addresses, so the file's page goes there (session.js) and the Desk opens what the address names."""
        page = self.thin(['support'])
        page.evaluate("window.OKS=[];addEventListener('message',e=>{if(e.data&&e.data.source==='desk'&&e.data.type==='open-link')OKS.push(e.data.ok);})")
        page.evaluate("path=>postMessage({source:'thinclient',type:'open-link',path},location.origin)", '/#open:' + self.FILE)
        self.assertTrue(self.file_shown(page))
        self.assertEqual(page.evaluate('OKS'), [True])
        page.close()
        page = self.thin(['support'], query='?thinclient=1&open=' + quote(self.FILE, safe=''))   # the Desk was loaded anew for it
        self.assertTrue(self.file_shown(page))

    def test_every_receiver_takes_both_ids_of_a_file_and_no_log_holds_them(self):
        """file_links.kept_files makes two ids: the link's own and a person's own (the archive's Open)."""
        app = wc.ROOT / 'erpnext_drive_integrations'
        made = (app / 'file_links/kept_files.py').read_text(encoding='utf-8')
        self.assertIn(r"LINK, PERSONAL = r'[A-Za-z0-9_-]{43}', r'([A-Za-z0-9-]{4,70})_([0-9a-f]{64})'", made, 'another form: check the receivers below')
        for path in (app / 'www/place_holder.html', app / 'public/session.js', app / 'file_archive/kinds/links.py',
                     wc.ROOT / 'integrations/desktop-client/app/src/core.js'):
            self.assertIn('[A-Za-z0-9_-]{20,140}', path.read_text(encoding='utf-8'), f'{path.name}: 43, and 69 to 135 characters')
        nginx = (wc.ROOT / 'deployment/erp/frappe.conf.template').read_text(encoding='utf-8')
        block = nginx[nginx.index('location ~ ^/((mail|chat)-signed-in|received-file|'):]
        self.assertIn('access_log off;', block[:block.index('}')])
        self.assertIn(r'file_links\.file_requests\.received)$', block[:block.index('{')])

    def test_the_file_page_on_its_own_goes_to_the_desk_only_on_a_thin_client(self):
        js = (wc.ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
        out = wc.node(r"""const run=(href,thin,framed)=>{const u=new URL(href),went=[];const location={hostname:u.hostname,pathname:u.pathname,search:u.search,hash:u.hash,origin:u.origin,href,replace:x=>went.push(x)};
const window={location,matchMedia:()=>({matches:false})};window.self=window;window.top=framed?{}:window;const document={cookie:thin?'a=1; cloud_thinclient=1':'a=1'};
try{new Function('window','location','document','localStorage','matchMedia','history',CODE)(window,location,document,{getItem:()=>null},window.matchMedia,{});}catch(_){}return went;};
const at='https://erp.example.com/received-file?id='+'a'.repeat(43);console.log(JSON.stringify([run(at,true),run(at,false),run(at,true,true),run('https://erp.example.com/received-file?id=x',true),run('https://files.example.com/received-file?id='+'a'.repeat(43),true)]));""".replace('CODE', json.dumps(js)))
        self.assertEqual(out[0], ['/#open:' + self.FILE], 'after a #, so no server log holds the id')
        self.assertEqual(out[1:], [[], [], [], []])

    def test_a_download_told_by_the_thin_client_is_recorded_once(self):
        self.answers('web_sites_api.record', lambda b: {'ok': True} if b['site'] == 'tax' else {'ok': False, 'error': 'not_found'})
        page = self.thin(['support'], )
        tell = lambda **d: page.evaluate("d=>postMessage(Object.assign({source:'thinclient',type:'download'},d),location.origin)", d)
        tell(site='tax', name='Form.pdf', size=12)
        self.run_on(page, 5000)
        self.assertEqual(self.called('record'), [{'site': 'tax', 'direction': 'down', 'name': 'Form.pdf', 'size': 12}])
        tell(site='tax', name='No size.pdf')
        tell(site='nobody', name='x.pdf', size=1)
        tell(site={'a': 1}, name='x.pdf')
        tell(name='x.pdf')
        self.run_on(page, 130000)       # an ERP that says no is not asked again
        self.assertEqual([(b['site'], b['size']) for b in self.called('record')], [('tax', 12), ('tax', 0), ('nobody', 1)])
        self.assertEqual(self.notice(page), '')

    def test_only_a_path_on_our_own_host_opens(self):
        for path in ('', None, 'https://evil.example.net/x', '//evil.example.net/x', '/\\\\evil.example.net', 'javascript:1', '/desk/user', '/api/method/x?id=' + 'a' * 43, '/received-file?id=abc', '/received-file?id=' + 'a' * 43 + '&x=1'):
            self.answers('file_archive.api.news', {'ok': True, 'news': [{'id': 'm1', 'kind': 'links', 'file': 'K', 'name': 'Old.pdf', 'event': 'arrived', 'until': '2027-03-14', 'open': path}]})
            page = self.base(client=False)
            self.run_on(page, 6000)
            self.assertIn('is back from the archive', self.notice(page))
            self.assertNotIn('Open', self.buttons(page), path)
            page.close()

    # ---- file requests in mail

    def test_mails_file_requests(self):
        states = {'<a@x>': 'not_asked', '<b@x>': 'made up'}
        self.answers('file_links.file_requests.state', lambda b: {'state': states.get(b['message_id'], 'not_a_file_link')})
        self.answers('file_links.file_requests.ask', lambda b: {'state': 'asked' if b['confirmed'] else 'confirm'})
        page = self.base(client=False)
        frame = lambda host: next(f for f in page.frames if f.url.startswith('https://%s.example.com' % host))
        listen = "window.GOT=[];addEventListener('message',e=>{if(e.data&&e.data.type==='file-request')GOT.push([e.origin,e.data]);})"
        frame('mail').evaluate(listen)
        frame('chat').evaluate(listen)
        def say(host, **data):
            frame(host).evaluate("d=>parent.postMessage(Object.assign({source:'cloud-session',type:'file-request'},d),'https://erp.example.com')", data)
            self.run_on(page, 1000)
        link = 'https://files.example.net/f/1'
        say('mail', id='1', call='state', message_id='<a@x>', user='someone@example.com')
        say('mail', id='2', call='ask', message_id='<a@x>', link=link, confirmed='yes')
        say('mail', id='3', call='ask', message_id='<a@x>', link=link, confirmed=True)
        say('mail', id='4', call='state', message_id='<b@x>')
        for wrong in ({'call': 'delete', 'message_id': '<a@x>'}, {'call': '../x', 'message_id': '<a@x>'}, {'call': 'state'}, {'call': 'constructor', 'message_id': '<a@x>'},
                      {'call': 'ask', 'message_id': '<a@x>', 'link': 'javascript:1'}, {'call': 'state', 'message_id': ['<a@x>']}):
            say('mail', id='w', **wrong)
        say('chat', id='5', call='state', message_id='<a@x>')
        got = frame('mail').evaluate('GOT')
        self.assertEqual({o for o, _ in got}, {'https://erp.example.com'})
        self.assertEqual(got[0][1], {'source': 'cloud-desk', 'type': 'file-request', 'id': '1', 'state': 'not_asked'})
        self.assertEqual([(d['id'], d['state']) for _, d in got], [('1', 'not_asked'), ('2', 'confirm'), ('3', 'asked'), ('4', None)] + [('w', None)] * 6)
        self.assertEqual(self.calls, [('state', {'message_id': '<a@x>'}), ('ask', {'message_id': '<a@x>', 'link': link, 'confirmed': False}),
                                      ('ask', {'message_id': '<a@x>', 'link': link, 'confirmed': True}), ('state', {'message_id': '<b@x>'})])
        self.assertEqual(frame('chat').evaluate('GOT'), [], 'only Mail may ask')
        self.assertEqual(self.notice(page), '')

    def test_without_the_erps_answer_mail_gets_null(self):
        page = self.base(client=False)
        mail = next(f for f in page.frames if 'mail.example' in f.url)
        mail.evaluate("window.GOT=[];addEventListener('message',e=>{if(e.data&&e.data.type==='file-request')GOT.push(e.data.state);});parent.postMessage({source:'cloud-session',type:'file-request',id:'1',call:'state',message_id:'<a@x>'},'https://erp.example.com')")
        self.run_on(page, 1000)
        self.assertEqual(mail.evaluate('GOT'), [None])

    def test_an_uploaded_file_back_from_the_archive(self):
        self.answers('file_archive.api.news', [{'ok': True, 'news': [{'id': 'm2', 'kind': 'links', 'file': 'KMF-1', 'name': 'Plan.pdf', 'event': 'late', 'until': None}]},
                                               {'ok': True, 'news': [{'id': 'm2', 'kind': 'links', 'file': 'KMF-1', 'name': 'Plan.pdf', 'event': 'arrived', 'until': '2027-03-14 00:00:00'}]}])
        self.answers('file_archive.api.seen', {'ok': True})
        page = self.base(client=False)
        self.run_on(page, 6000)
        self.assertEqual((self.notice(page), self.buttons(page)), ('Plan.pdf is taking longer than 24 hours. Your administrator has been told.', ['OK']))
        self.press(page, 'OK')
        page.clock.fast_forward(300000)
        self.run_on(page, 2000)
        self.assertEqual(self.notice(page), 'Plan.pdf is back from the archive. You can open it until 14 March.', 'late first, then here: both are told')

    # ---- three places, one page

    def test_a_plain_browser_has_no_client_parts(self):
        page = self.base(client=False)
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())
        self.assertFalse(page.locator('#ph-web').is_visible())
        self.run_on(page, 61000)
        for name in ('support_help.api.mine', 'web_sites_api.', 'cover'):
            self.assertFalse([a for a in self.asked if name in a[1]], name)
        self.assertFalse([a for a in self.asked if '//127.0.0.1' in a[1]])

    def test_an_older_windows_client_works_without_the_new_functions(self):
        page = self.base()
        self.assertFalse(page.locator('#ph-web').is_visible())
        page.click('#ph-user')
        self.assertFalse(page.locator('#ph-help-open').is_visible())


if __name__ == '__main__':
    unittest.main()
