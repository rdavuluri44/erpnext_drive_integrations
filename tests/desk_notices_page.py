"""The page, the stand-ins and the helpers that the test_desk_notices files have in common; no test of its own.
Written with AI assistance.
"""
import unittest
from pathlib import Path

from tests import test_desk_windows_client as wc

PAGE, SCRIPT = wc.PAGE, wc.SCRIPT
ROOT = Path(__file__).resolve().parents[1]
RELAY_PASS = 'c' * 32 + '/1-' + 'a' * 64 + '-' + 'b' * 64   # as support_help.relay_api.address makes it


def part(name):
    return SCRIPT[SCRIPT.index('/* %s-BEGIN */' % name):SCRIPT.index('/* %s-END */' % name)]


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
# The thin client's Web helper: a stand-in in the page.
THIN_WEB = """window.thinclientWebToken='t';window.WEBNOW={show:404,shown:false};{const was=window.fetch;window.fetch=(u,o)=>{u=String(u);if(!u.includes(':8768'))return was(u,o);if(u.endsWith('/web/top')){(WEBNOW.tops??=[]).push(JSON.parse(o.body).top);const s=WEBNOW.top??200;return s?Promise.resolve(new Response(s===200?'{"ok":true}':'{"error":"unknown"}',{status:s})):Promise.reject(new TypeError('Failed to fetch'));}
if(o&&o.body||u.endsWith('/web/hide'))(WEBNOW.said??=[]).push(u.split('/').pop());
const say=(status,x)=>Promise.resolve(new Response(JSON.stringify(x),{status,headers:{'Content-Type':'application/json'}}));if(u.endsWith('/web/show')){WEBNOW.site=JSON.parse(o.body).site;if(WEBNOW.show===200)WEBNOW.shown=true;return say(WEBNOW.show,WEBNOW.show===200?{ok:true}:{error:'unknown-site'});}
if(u.endsWith('/web/status'))return say(200,{available:true,open:WEBNOW.open??WEBNOW.shown,shown:WEBNOW.shown,switched:WEBNOW.switched,sites:[],unsaved:[]});return say(200,u.includes('/downloads')?[]:{ok:true});};}"""
VIEWER = """export async function open(url,ticket,element,{onCovered,onEnded}){window.PICTURE={url,ticket,onCovered,onEnded,closed:0};element.textContent='picture';return{close(){window.PICTURE.closed++;}};}"""


class Browser(unittest.TestCase):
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

    def outside(self, page, event):
        page.evaluate('([e])=>{OUTSIDE(e);}', [event])
        self.run_on(page, 1000)

    def typed(self, page, text):
        """What the box offers for it: [the lines, the text beneath them]."""
        if not page.locator('#ph-commands').is_visible():
            page.keyboard.press('Alt+Space')
        page.fill('#ph-cmd-find', text)
        self.run_on(page, 2000)
        return [page.locator('#ph-cmd-list [role=option]').all_inner_texts(), page.locator('#ph-cmd-none').inner_text()]

    def states(self, **more):
        """The ERP's answers as web_sites_api.ask gives them."""
        never, sent = {'ok': True, 'state': 'never'}, {'ok': True, 'state': 'sent'}
        self.answers('web_sites_api.sites', {'sites': [SITE]})
        self.answers('web_sites_api.ask', lambda b: {'tax.example.net': {'ok': True, 'state': 'allowed'}, 'mail.example.org': never, 'waiting.example.org': {'ok': True, 'state': 'waiting'},
                                                     'co.in': {'ok': False, 'error': 'not_address'}}.get(b['host']) or (more.get('sent', sent) if b['reason'] else {'ok': False, 'error': 'no_reason'}))

    FRONT = """()=>[document.getElementById('ph-web').getAttribute('aria-current')==='page',
[...document.querySelectorAll('a[data-app-id][aria-current],#ph-home[aria-current]')].map(a=>a.dataset.appId||'home'),document.activeElement.tagName==='IFRAME'?document.activeElement.src.includes('/desk/setup'):false]"""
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

    ORDER = """()=>{window.ORDER=[];const was=EXTRA.support.close;EXTRA.support.close=()=>{ORDER.push('close, held: '+document.documentElement.classList.contains('ph-view-hold'));return was();};
new MutationObserver(l=>ORDER.push(document.documentElement.classList.contains('ph-view-hold')?'held':'free')).observe(document.documentElement,{attributes:true,attributeFilter:['class']});}"""
    THIN = """window.POSTED=[];window.ANSWERS=true;addEventListener('message',e=>{const d=e.data;if(!d||d.source!=='desk'||!['support-open','cover','support-close'].includes(d.type))return;POSTED.push(d);
if(ANSWERS&&d.type==='cover')postMessage({source:'thinclient',type:'cover-ok',seq:d.seq},location.origin);});"""

    def thin(self, can, **over):
        page = self.base(client=False, first=self.THIN, **{'query': '?thinclient=1', **over})
        page.evaluate("can=>{window.thinclientInfo={tc_desk:'',tc_version:'v1.60',can};dispatchEvent(new Event('thinclient-info'));}", can)
        self.run_on(page, 1000)
        return page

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

    FILE = '/received-file?id=' + 'a' * 43

    def file_shown(self, page):
        """The page of the file stands in the business system's place."""
        for _ in range(20):
            self.run_on(page, 1000)
            if page.evaluate("()=>{const f=document.querySelector('#ph-frames iframe[name=place-holder-erpnext]');try{return!!f&&!f.hidden&&f.contentWindow.location.href.includes('/received-file');}catch(_){return false;}}"):
                return True
            page.wait_for_timeout(100)
        return False

    PROBLEM = 'Something went wrong. We reported it as problem %s. You do not need to do anything.'

    def not_saved(self, reason, says):
        """A download the Windows client gave that Drive refuses three times."""
        self.answers('admin_alerts.problems.report', says)
        self.calls.clear()
        page = self.client()
        page.evaluate("document.querySelector('[data-app-id=drive]').click()")
        self.run_on(page, 1000)
        next(f for f in page.frames if 'drive.example' in f.url).evaluate("r=>{window.DRIVE_SAYS={ok:false,reason:r};}", reason)
        page.evaluate("ON.download({name:'Secret plan.pdf',from:'https://mail.example.com/x',blob:new Blob(['x'])})")
        for _ in range(12):
            self.run_on(page, 4000)
            if self.notice(page):
                break
        return page

    NAME = {'name': 'Ravi <b>&"Kumar', 'strength': 3}

    def marks(self, page, clip=None):
        """How many points of the picture are darker or lighter than the plain grey laid under everything."""
        from io import BytesIO
        from PIL import Image
        shot = Image.open(BytesIO(page.screenshot(clip=clip))).convert('L')
        plain = max(shot.getcolors(1 << 24))[1]
        return sum(n for n, v in shot.getcolors(1 << 24) if abs(v - plain) > 6)

    def shown_name(self, page):
        for _ in range(100):
            if page.evaluate("document.getElementById('ph-name').style.backgroundImage!==''"):
                return
            page.wait_for_timeout(20)
        self.fail('no picture')
