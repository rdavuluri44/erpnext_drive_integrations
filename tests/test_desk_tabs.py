"""P369 step 1: the Desk's tab row for every application (owner, 22 and 23 December 2026, the agreed screens, tables A,
B, C and E; 25 December 2026, P198: Ctrl+Tab between tabs).

| Situation | What shows | Choices |
| Drive in front (PC and thin client) | Tab row: Drive (fixed, first, no ×) · file · file… | Click; × closes |
| A file's tab on a PC | A small button, tooltip "Open in its own window. The file reloads there."; the same on right-click | Click it |
| The file is still saving | The button greyed; tooltip "Wait until it's saved, then open it in its own window." | Wait |
| Done | The tab leaves the row; the file opens in a new window of the same browser, without the Desk bar | — |
| The browser blocked the new window | "The window did not open: the browser blocked it. The file stays here. Allow pop-ups for this site, then try again." | Allow; try again |
| The thin client | No such button (P276) | — |
| Admin in front | Admin · Alerts · Devices · Thin clients (only those the person may open), opens on the first | Click; Ctrl+Tab (Shift: back) |
| A tab of our own pages did not open | "This page did not open. Nothing was changed." and "Try again" | Try again |
| Badges | Admin icon and Alerts tab: alerts not seen yet; Thin clients: how many wait; 0 or unknown: none; over 99: "99+" | — |
| Going Home or elsewhere and back | The same tab | — |
| Closing the browser while a file is saving | The browser's own "Leave site?" | Stay; leave |

The shared row, the Drive block and the Admin block of the Desk page run here in node against a small stand-in for the
page (no browser); the model of P277 is the real one.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
MODEL = SCRIPT[SCRIPT.index('/* P277-MODEL-BEGIN */'):SCRIPT.index('/* P277-MODEL-END */')]
SWITCH_MODEL = SCRIPT[SCRIPT.index('/* P277-SWITCH-BEGIN */'):SCRIPT.index('/* P277-SWITCH-END */')]
KEYS = SCRIPT[SCRIPT.index('/* DESK-KEYS-BEGIN */'):SCRIPT.index('/* DESK-KEYS-END */')]
SHARED = SCRIPT[SCRIPT.index('/* P369 step 1 (owner, 22 and 23 December 2026: "editor tabbed view'):SCRIPT.index('/* Deep links.')]
# up to the tabs of the business system, Chat and Mail: those are tried in the whole page (tests/test_desk_page_tabs.py)
BLOCKS = SCRIPT[SCRIPT.index('var fileTabs=null;'):SCRIPT.index('/* P369 step 3 (owner,')]

A = '/external-onlyoffice/personal/admin/Budget%202027.xlsx?fileId=a%24b%211'
B = '/external-onlyoffice/personal/admin/Notes.docx?fileId=a%24b%212'

OWN = 'Open in its own window. The file reloads there.'
OWN_WAIT = "Wait until it's saved, then open it in its own window."
BLOCKED = ('The window did not open: the browser blocked it. The file stays here. Allow pop-ups for this site, then '
           'try again.')
FAIL = 'This page did not open. Nothing was changed.'

STAND_IN = r"""
function giveFocus(f){f?.focus();}   // when a page is given the keyboard: tests/test_desk_keys.py, in a browser
class El{constructor(tag){this.tagName=String(tag).toUpperCase();this.children=[];this.attrs={};this.dataset={};this.ls={};this.hidden=false;this.style={};this._t='';this.className='';this.parent=null;this.title='';this.type='';
  if(this.tagName==='IFRAME'){const self=this;this.contentWindow={performance:{getEntriesByType:()=>[{responseStatus:STATUS[self.src]||200}]},addEventListener:(t,f)=>{(self.inner[t]=self.inner[t]||[]).push(f);}};this.inner={};}}
 get contentDocument(){return STATUS[this.src]==='offline'?null:{URL:'https://erp.example.com'+this.src};}
 append(...ns){for(let n of ns){if(typeof n==='string'){const t=new El('#text');t._t=n;n=t;}n.parent=this;this.children.push(n);}}
 replaceChildren(...ns){for(const c of this.children)c.parent=null;this.children=[];this.append(...ns);}
 set textContent(v){this._t=String(v);this.children=[];}get textContent(){return this._t+this.children.map(c=>c.textContent).join('');}
 setAttribute(k,v){this.attrs[k]=String(v);}getAttribute(k){return k in this.attrs?this.attrs[k]:null;}removeAttribute(k){delete this.attrs[k];}
 addEventListener(t,f){(this.ls[t]=this.ls[t]||[]).push(f);}
 fire(t,e){const ev=Object.assign({prevented:0,preventDefault(){this.prevented++;},stopPropagation(){},clientX:10,clientY:10,target:this},e||{});for(const f of this.ls[t]||[])f(ev);return ev;}
 all(){return this.children.flatMap(c=>[c,...c.all()]);}
 get firstChild(){return this.children[0]||null;}querySelectorAll(){return[];}
 querySelector(q){if(q==='b')return this.children.find(c=>c.tagName==='B')||null;if(q==='[data-current]')return this.all().find(c=>'current' in c.dataset)||null;if(q===':scope>b')return this.children.find(c=>c.tagName==='B')||null;return null;}
 contains(n){return n===this||this.all().includes(n);}
 scrollIntoView(){}focus(){FOCUS.at=this;}remove(){if(this.parent){this.parent.children=this.parent.children.filter(c=>c!==this);this.parent=null;}REMOVED.push(this);}
 get offsetHeight(){return 30;}get offsetWidth(){return 200;}
 get classList(){const self=this;return{toggle(c,on){const s=new Set(self.className.split(' ').filter(Boolean));if(on===undefined?!s.has(c):on)s.add(c);else s.delete(c);self.className=[...s].join(' ');},contains:c=>self.className.split(' ').includes(c),add(c){this.toggle(c,true);}};}}
const STATUS={},FOCUS={},REMOVED=[],DOC={};
const body=new El('body'),container=new El('main'),row=new El('div'),strip=new El('nav');row.hidden=true;
const adminIcon=new El('a');adminIcon.dataset.appId='admin';strip.append(adminIcon);
strip.querySelector=q=>q==='[data-app-id="admin"]'?adminIcon:null;
const nodes={'ph-filetabs':row,'ph-filetab-data':{textContent:JSON.stringify({files_open_max:8})}};
const $=id=>nodes[id]||null;
const document={createElement:t=>new El(t),createElementNS:(ns,t)=>new El(t),body,hidden:false,addEventListener:(t,f)=>{(DOC[t]=DOC[t]||[]).push(f);}};
const WIN={};const addEventListener=(t,f)=>{(WIN[t]=WIN[t]||[]).push(f);};
const OPENED=[];let POPUP={};const window={open:(u,n,f)=>{OPENED.push([u,n,f]);return POPUP;},__cloudSigningOut:false};
const location={pathname:'/place_holder',href:'https://erp.example.com/place_holder',origin:'https://erp.example.com'};
const innerWidth=1200,innerHeight=800,outerWidth=1400,outerHeight=900;
const TOLD=[];const tell=(f,type,extra)=>{TOLD.push([f.name,type,extra&&extra.path||'']);return true;};
const sendLook=()=>{},showCovers=()=>{},uncover=()=>{},appCount=()=>{},clean=x=>x,finish=()=>{};let asking=null,leaving=null;const answers={notes:new Map()};
const SANDBOX='allow-same-origin',SANDBOX_ADMIN=SANDBOX;const inside=(app,p)=>typeof p==='string'&&p.startsWith('/')?'https://drive.example.com'+p:'';
const frames=new Map(),tabFrames=new Set();
const APPS=[{id:'drive',name:'Drive',url:'https://drive.example.com/files/spaces/projects'},{id:'admin',name:'Admin',url:'/admin-board',tabs:TABS}];
const manifest=new Map(APPS.filter(a=>a.id!=='admin'||TABS.length).map(a=>[a.id,a]));
const frameFor=id=>{let f=frames.get(id);if(!f){f=new El('iframe');f.name='drive-browser';f.src=manifest.get(id).url;container.append(f);frames.set(id,f);}return f;};
const fromHash=()=>({id:'',path:''});
let BADGES={alerts:3,waiting:0};const CALLS=[];const call=async m=>{CALLS.push(m);if(BADGES===null)throw new Error('down');return BADGES;};
const TIMERS=[];const setTimeout=(f,ms)=>{TIMERS.push([f,ms]);return TIMERS.length;};const clearTimeout=n=>{if(TIMERS[n-1])TIMERS[n-1][0]=()=>{};};const setInterval=()=>1;
const thinClient=THIN,ownWindow=false,keyClient=true;
/* the Desk's show(): an application in front */
const front=id=>{body.className=id?'ph-active':'';for(const[k,f]of frames)f.hidden=k!==id;deskTabs.shown(id);};
/* what the row shows */
const tabs=()=>row.children.filter(c=>c.className.startsWith('ph-ftab ')||c.className==='ph-ftab').map(t=>{const own=t.children.find(c=>c.className==='ph-ftab-own');const name=t.children[0];
 return{label:name._t,badge:(name.children.find(c=>c.tagName==='B')||{})._t||'',current:'current' in t.dataset,close:t.children.some(c=>c.className==='ph-ftab-close'),
  own:own?{title:own.title,off:own.getAttribute('aria-disabled')==='true'}:null};});
const note=()=>{const n=row.children.find(c=>c.className==='ph-ftab-note');return n?n._t:null;};
const tabEl=label=>row.children.find(t=>t.children[0]&&t.children[0]._t===label);
const drive=(f,d)=>{for(const h of WIN.message||[])h({origin:'https://drive.example.com',source:f.contentWindow,data:Object.assign({source:'cloud-session'},d)});};
const fileFrames=()=>container.children.filter(c=>c.tagName==='IFRAME'&&c.name.startsWith('place-holder-drive-file-'));
const adminFrames=()=>container.children.filter(c=>c.tagName==='IFRAME'&&c.name.startsWith('place-holder-admin-'));
const panel=()=>container.children.find(c=>c.className==='ph-tab-fail');
const key=(back,target)=>{const e={ctrlKey:true,altKey:false,metaKey:false,shiftKey:back,key:'Tab',prevented:0,preventDefault(){this.prevented++;},stopImmediatePropagation(){}};if(target){for(const f of target.keydown||[])f(e);return e.prevented;}deskKeys.press(deskKey(e));return 1;};
const SHOWN=[],deskReport={panel:null,shown:v=>SHOWN.push(v)},reportPage=p=>p;
const out={};
"""

FILE_OPEN = f"""front('drive');const b=frames.get('drive');drive(b,{{type:'open-file',path:{json.dumps(A)}}});
const p1=fileFrames()[0];drive(p1,{{type:'file',open:true,path:{json.dumps(A)},at:{json.dumps(A)},saving:false}});"""


def run(scenario, thin=False, tabs=None):
    if tabs is None:
        tabs = []
    code = ('const TABS=' + json.dumps(tabs) + ',THIN=' + json.dumps(thin) + ';' + STAND_IN + KEYS + MODEL + SWITCH_MODEL + SHARED + BLOCKS
            + '\ndeskKeys.press=name=>{const l=deskTabs.now();if(l&&l.pick.step(name==="tab-previous",l.tabs.find(t=>t.current).key)){const id=l.pick.done();l.tabs.find(t=>t.key===id).select();}};'
            + '\n(async()=>{' + scenario + '\nconsole.log(JSON.stringify(out));})();')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:2000])
    return json.loads(done.stdout)


ADMIN_TABS = [{'id': 'admin', 'name': 'Admin', 'url': '/admin-board'},
              {'id': 'alerts', 'name': 'Alerts', 'url': '/admin-alerts'},
              {'id': 'devices', 'name': 'Devices', 'url': '/private-network'},
              {'id': 'thin-clients', 'name': 'Thin clients', 'url': '/thin-clients'}]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DriveOnEveryComputer(unittest.TestCase):
    def test_a_pc_has_the_file_tabs_now(self):
        out = run(FILE_OPEN + "out.tabs=tabs();out.hidden=row.hidden;out.told=TOLD.map(t=>t[1]);")
        self.assertFalse(out['hidden'])
        self.assertEqual([t['label'] for t in out['tabs']], ['Drive', 'Budget 2027.xlsx'])
        self.assertFalse(out['tabs'][0]['close'], 'Drive is the fixed first tab, no ×')
        self.assertIsNone(out['tabs'][0]['own'])
        self.assertTrue(out['tabs'][1]['close'])
        self.assertEqual(out['tabs'][1]['own'], {'title': OWN, 'off': False})
        self.assertNotIn('new-tabs', out['told'])

    def test_the_thin_client_never_shows_open_in_its_own_window(self):
        out = run(FILE_OPEN + "out.tabs=tabs();tabEl('Budget 2027.xlsx').fire('contextmenu');"
                  "out.menu=!!body.children.find(c=>c.id==='ph-tab-menu');", thin=True)
        self.assertIsNone(out['tabs'][1]['own'])
        self.assertTrue(out['tabs'][1]['close'])
        self.assertFalse(out['menu'])

    def test_greyed_while_the_file_is_saving(self):
        out = run(FILE_OPEN + f"drive(p1,{{type:'file',open:true,path:{json.dumps(A)},at:{json.dumps(A)},saving:true}});"
                  "out.tabs=tabs();const own=tabEl('Budget 2027.xlsx').children.find(c=>c.className==='ph-ftab-own');"
                  "own.fire('click');out.opened=OPENED.length;")
        self.assertEqual(out['tabs'][1]['own'], {'title': OWN_WAIT, 'off': True})
        self.assertEqual(out['opened'], 0)

    def test_open_in_its_own_window_moves_the_file_out_of_the_row(self):
        out = run(FILE_OPEN + "const own=tabEl('Budget 2027.xlsx').children.find(c=>c.className==='ph-ftab-own');own.fire('click');"
                  "out.opened=OPENED;out.opener=POPUP.opener;out.tabs=tabs().map(t=>t.label);out.gone=REMOVED.includes(p1);"
                  "out.browser=!frames.get('drive').hidden;")
        url, target, features = out['opened'][0]
        self.assertEqual(url, '/place_holder?own_window=1#drive:' + A)
        self.assertEqual(target, '_blank')
        self.assertTrue(features.startswith('popup,'), 'a new window of the same browser, not a tab')
        self.assertIsNone(out['opener'])
        self.assertEqual(out['tabs'], ['Drive'])
        self.assertTrue(out['gone'], "the file's page here goes; it reloads in its window")
        self.assertTrue(out['browser'])

    def test_a_blocked_window_leaves_the_file_here_and_says_so(self):
        out = run(FILE_OPEN + "POPUP=null;tabEl('Budget 2027.xlsx').children.find(c=>c.className==='ph-ftab-own').fire('click');"
                  "out.tabs=tabs().map(t=>t.label);out.note=note();tabEl('Drive').children[0].fire('click');out.after=note();")
        self.assertEqual(out['tabs'], ['Drive', 'Budget 2027.xlsx'])
        self.assertEqual(out['note'], BLOCKED)
        self.assertEqual(out['after'], '', 'the note goes once the person moves on')

    def test_right_click_offers_the_same(self):
        out = run(FILE_OPEN + "const ev=tabEl('Budget 2027.xlsx').fire('contextmenu');const m=body.children.find(c=>c.id==='ph-tab-menu');"
                  "out.prevented=ev.prevented;out.items=m.children.map(c=>[c._t,c.title,c.getAttribute('role')]);m.children[0].fire('click');"
                  "out.opened=OPENED.length;out.hidden=m.hidden;"
                  "out.driveMenu=(()=>{tabEl('Drive').fire('contextmenu');return m.hidden;})();")
        self.assertEqual(out['prevented'], 1)
        self.assertEqual(out['items'], [['Open in its own window', OWN, 'menuitem']])
        self.assertEqual(out['opened'], 1)
        self.assertTrue(out['hidden'])
        self.assertTrue(out['driveMenu'], "Drive's own tab has no such menu")

    def test_ctrl_tab_between_the_tabs(self):
        out = run(FILE_OPEN + f"drive(frames.get('drive')||b,{{type:'open-file',path:{json.dumps(B)}}});"
                  "out.a=tabs().filter(t=>t.current).map(t=>t.label);key(false);out.b=tabs().filter(t=>t.current).map(t=>t.label);"
                  "key(false);out.c=tabs().filter(t=>t.current).map(t=>t.label);")
        self.assertEqual(out['a'], ['Notes.docx'])
        self.assertEqual(out['b'], ['Budget 2027.xlsx'])
        self.assertEqual(out['c'], ['Notes.docx'])

    def test_closing_the_browser_while_a_file_is_saving_asks(self):
        out = run(FILE_OPEN + "const ask=()=>{const e={prevented:0,preventDefault(){this.prevented++;},returnValue:'x'};for(const f of WIN.beforeunload)f(e);return e.prevented;};"
                  f"out.idle=ask();drive(p1,{{type:'file',open:true,path:{json.dumps(A)},at:{json.dumps(A)},saving:true}});out.saving=ask();"
                  "window.__cloudSigningOut=true;out.signingOut=ask();")
        self.assertEqual(out['idle'], 0)
        self.assertEqual(out['saving'], 1)
        self.assertEqual(out['signingOut'], 0)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class AdminTabs(unittest.TestCase):
    def test_the_tabs_in_their_order_opening_on_the_first(self):
        out = run("front('admin');out.tabs=tabs();out.frames=adminFrames().map(f=>[f.src,f.hidden]);"
                  "out.ours=[...tabFrames].length;", tabs=ADMIN_TABS)
        self.assertEqual([t['label'] for t in out['tabs']], ['Admin', 'Alerts', 'Devices', 'Thin clients'])
        self.assertEqual([t['current'] for t in out['tabs']], [True, False, False, False])
        self.assertFalse(any(t['close'] or t['own'] for t in out['tabs']), 'fixed tabs: no ×, no own window')
        self.assertEqual(out['frames'], [['/admin-board', False]], 'only the tab shown is loaded')
        self.assertEqual(out['ours'], 1)

    def test_only_the_tabs_the_person_may_open(self):
        out = run("front('admin');out.tabs=tabs().map(t=>t.label);out.frames=adminFrames().map(f=>f.src);",
                  tabs=[t for t in ADMIN_TABS if t['id'] == 'thin-clients'])
        self.assertEqual(out['tabs'], ['Thin clients'])
        self.assertEqual(out['frames'], ['/thin-clients'])

    def test_switching_by_click_and_keys_and_coming_back(self):
        out = run("front('admin');tabEl('Devices').children[0].fire('click');out.a=adminFrames().map(f=>[f.src,f.hidden]);"
                  "key(false);out.b=tabs().filter(t=>t.current).map(t=>t.label);key(false);"
                  "out.c=tabs().filter(t=>t.current).map(t=>t.label);"
                  "front('drive');out.away=adminFrames().every(f=>f.hidden);front('admin');out.back=tabs().filter(t=>t.current).map(t=>t.label);",
                  tabs=ADMIN_TABS)
        self.assertEqual(out['a'], [['/admin-board', True], ['/private-network', False]])
        self.assertEqual(out['b'], ['Admin'], 'the one used before')
        self.assertEqual(out['c'], ['Devices'], 'and back')
        self.assertTrue(out['away'])
        self.assertEqual(out['back'], ['Devices'])

    def test_keys_pressed_in_our_own_page_move_the_tabs(self):
        out = run("front('admin');const f=adminFrames()[0];f.ls.load.forEach(h=>h());out.k=key(false,f.inner);"
                  "out.cur=tabs().filter(t=>t.current).map(t=>t.label);", tabs=ADMIN_TABS)
        self.assertEqual(out['k'], 1)
        self.assertEqual(out['cur'], ['Alerts'])

    def test_a_page_that_did_not_open_says_so_and_tries_again(self):
        out = run("STATUS['/admin-board']=502;front('admin');const f=adminFrames()[0];f.ls.load.forEach(h=>h());"
                  "out.panel=[panel().hidden,panel().children.map(c=>c._t)];out.frameHidden=f.hidden;"
                  "delete STATUS['/admin-board'];panel().children[1].fire('click');const g=adminFrames()[0];"
                  "out.fresh=g!==f&&REMOVED.includes(f);g.ls.load.forEach(h=>h());out.after=[panel().hidden,g.hidden];", tabs=ADMIN_TABS)
        self.assertEqual(out['panel'], [False, [FAIL, 'Try again']])
        self.assertTrue(out['frameHidden'])
        self.assertTrue(out['fresh'])
        self.assertEqual(out['after'], [True, False])

    def test_no_answer_in_20_seconds_and_no_page_at_all(self):
        out = run("front('admin');const t=TIMERS.find(x=>x[1]===20000);t[0]();out.timeout=panel().hidden;"
                  "tabEl('Devices').children[0].fire('click');STATUS['/private-network']='offline';adminFrames()[1].ls.load.forEach(h=>h());"
                  "out.offline=panel().hidden;STATUS['/thin-clients']=403;tabEl('Thin clients').children[0].fire('click');"
                  "adminFrames()[2].ls.load.forEach(h=>h());out.refused=[panel().hidden,adminFrames()[2].hidden];", tabs=ADMIN_TABS)
        self.assertFalse(out['timeout'])
        self.assertFalse(out['offline'])
        self.assertEqual(out['refused'], [True, False], "a refusal is the page's own text")

    def test_badges_on_the_icon_and_the_tabs(self):
        out = run("front('admin');await new Promise(r=>setImmediate(r));const icon=()=>adminIcon.children.find(c=>c.tagName==='B');"
                  "out.a=[icon().hidden,icon()._t,tabs().map(t=>t.badge)];"
                  "BADGES={alerts:0,waiting:120};adminFrames()[0];tabEl('Alerts').children[0].fire('click');adminFrames()[1].ls.load.forEach(h=>h());"
                  "await new Promise(r=>setImmediate(r));out.b=[icon().hidden,tabs().map(t=>t.badge)];"
                  "BADGES=null;tabEl('Admin').children[0].fire('click');tabEl('Alerts').children[0].fire('click');adminFrames()[1].ls.load.forEach(h=>h());"
                  "await new Promise(r=>setImmediate(r));out.c=[icon().hidden,tabs().map(t=>t.badge)];out.calls=CALLS;", tabs=ADMIN_TABS)
        self.assertEqual(out['a'], [False, '3', ['', '3', '', '']])
        self.assertEqual(out['b'], [True, ['', '', '', '99+']], 'the Alerts tab loaded: its alerts are seen')
        self.assertEqual(out['c'], [True, ['', '', '', '']], 'unknown: no badge')
        self.assertTrue(all(c == 'erpnext_drive_integrations.admin_board.api.badges' for c in out['calls']))

    def test_a_link_to_one_of_the_pages_opens_its_tab(self):
        out = run("front('');out.ok=deskTabs.openIn('admin','/private-network?x=1');out.no=deskTabs.openIn('admin','/app/user');"
                  "front('admin');out.cur=tabs().filter(t=>t.current).map(t=>t.label);", tabs=ADMIN_TABS)
        self.assertTrue(out['ok'])
        self.assertFalse(out['no'])
        self.assertEqual(out['cur'], ['Devices'])

    def test_no_row_without_tabs_and_none_for_home(self):
        out = run("front('');out.home=row.hidden;front('drive');out.drive=row.hidden;", tabs=[])
        self.assertTrue(out['home'])
        self.assertFalse(out['drive'])


class Texts(unittest.TestCase):
    """Only the agreed texts are new; the own window is the Desk page without its bar."""

    def test_the_new_texts_are_the_agreed_ones(self):
        for text in (OWN, "Wait until it\\'s saved, then open it in its own window.", BLOCKED, FAIL,
                     "OWN_LABEL='Open in its own window'", "AGAIN='Try again'"):
            self.assertIn(text, SCRIPT)
        self.assertNotIn("'Copy link", SCRIPT, 'answer 1, 22 December 2026: no separate browser')
        self.assertNotIn('Close a tab first', SCRIPT, 'the other apps\' limit comes with steps 3 to 5')

    def test_the_own_window(self):
        code = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
        self.assertIn("context.own_window = frappe.form_dict.get('own_window') == '1'", code)
        self.assertIn('<html lang="en"{% if own_window %} class="ph-own"{% endif %} data-colour="{{ desk_colour | e }}">', PAGE)
        self.assertIn('.ph-own{--ph-bar:0px}.ph-own #ph-top,.ph-own #ph-filetabs{display:none!important}', PAGE)
        self.assertIn('{% if not own_window %}<script defer src="/assets/erpnext_drive_integrations/team_tasks/inbox.js">'
                      '</script>{% endif %}', PAGE)
        # nothing counted or loaded hidden there, and no tabs
        self.assertIn('if(!ownWindow){setInterval(()=>{if(!document.hidden)void ownCounts();},60000);void ownCounts();}', SCRIPT)
        self.assertIn("if(!ownWindow&&matchMedia('(min-width:768px)').matches)", SCRIPT)
        self.assertIn("if(!ownWindow&&app&&DRIVE_AT&&$('ph-filetabs')&&deskTabs){", SCRIPT)
        self.assertIn('if(!ownWindow&&app&&list.length&&deskTabs){', SCRIPT)

    def test_sign_out_does_not_wait_for_a_page_that_never_answers(self):
        self.assertIn("const talks=f=>{try{return f.contentWindow.location.origin!==location.origin||!!f.contentWindow.__cloudSessionGuard;}catch(_){return true;}};", SCRIPT)
        self.assertIn("if(talks(f)&&tell(f,'signout'))leaving.add(f.contentWindow);", SCRIPT)


if __name__ == '__main__':
    unittest.main()
