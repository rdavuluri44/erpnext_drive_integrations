"""P268 (owner, 20 December 2026: "we agreed on keeping recent files on left pane of the drive. i cant find it
anywhere", then "need this, add now"): recent files in Drive's left pane.

The screen (the owner's table):

| Situation | What shows | Next |
| Normal | heading "Recent", the 10 files the person opened or changed last, newest first, each with its name (no time, owner, 22 December 2026) | click: opens it |
| None yet | "No recent files yet." | — |
| Can't load | "Recent files could not be loaded." | reopen Drive |

The block of integrations/drive/workspace.js is run in node with a small stand-in for the page (the left pane, Drive's
search answer, window.open); the rest is pinned as text. The look is checked on the test site.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
_AT = DRIVE.index('/* P268 (owner, 20 December 2026')
BLOCK = DRIVE[_AT:DRIVE.index('\n})();', _AT) + 6]

STAND_IN = r"""
const opened=[],calls=[];let SCENE=__SCENE__;
const el=tag=>{const e={tagName:tag,children:[],parent:null,className:'',title:'',type:'',_text:'',listeners:{},
 get textContent(){return this._text+this.children.map(c=>c.textContent).join('|');},set textContent(v){this._text=String(v);this.children=[];},
 get isConnected(){let n=this;while(n.parent)n=n.parent;return n===document.documentElement;},
 append(...cs){for(const c of cs){c.parent=this;this.children.push(c);}},
 replaceChildren(){this.children=[];this._text='';},
 after(x){const p=this.parent,i=p.children.indexOf(this);x.parent=p;p.children.splice(i+1,0,x);},
 remove(){const p=this.parent;if(p)p.children.splice(p.children.indexOf(this),1);this.parent=null;},
 get nextElementSibling(){const p=this.parent;return p?p.children[p.children.indexOf(this)+1]||null:null;},
 setAttribute(k,v){this[k]=v;},addEventListener(t,f){(this.listeners[t]=this.listeners[t]||[]).push(f);},
 click(){for(const f of this.listeners.click||[])f();}};return e;};
const walk=(n,out)=>{out.push(n);for(const c of n.children)walk(c,out);return out;};
const documentElement=el('html'),head=el('head'),pane=el('div'),nav=el('nav');documentElement.append(head,pane);pane.append(nav);
const document={documentElement,head,visibilityState:'visible',createElement:el,addEventListener(){},
 querySelectorAll(sel){if(sel==='#web-nav-sidebar .oc-sidebar-nav')return SCENE.pane?[nav]:[];
  if(sel==='.uf-drive-recent')return walk(documentElement,[]).filter(n=>n.className==='uf-drive-recent');return [];}};
const store=o=>{const s=Object.assign({},o);Object.defineProperty(s,'getItem',{value:k=>s[k]??null,enumerable:false});return s;};
const localStorage=store(SCENE.token?{'oc_oAuth.user:https://sso.example.com/:web':JSON.stringify({access_token:'t'})}:{}),sessionStorage=store({});
const location={pathname:'/files/spaces/projects',search:SCENE.search||'',origin:'https://drive.example.com'};
const window={open:(u,t)=>{opened.push([u,t]);return {};}};
class MutationObserver{observe(){}}
const requestAnimationFrame=f=>f();
const setTimeout=f=>Promise.resolve().then(f);
const fetch=async(url,o)=>{calls.push([url,o.method,(o.body.match(/mtime:"([^"]*)"/)||[])[1]]);const r=SCENE.answers[calls.length-1];
 return r===undefined||r==='fail'?{ok:false,text:async()=>''}:{ok:true,text:async()=>JSON.stringify(r)};};
const v=(x)=>x===undefined?[]:[{textContent:x}];
class DOMParser{parseFromString(t){const rows=JSON.parse(t);return {getElementsByTagNameNS:(ns,n)=>n!=='response'?[]:rows.map(r=>({
 getElementsByTagNameNS:(ns2,k)=>k==='collection'?(r.folder?[1]:[]):k==='fileid'?v(r.id):k==='name'?v(r.name):
  k==='getlastmodified'?v(new Date(Date.now()-r.ago*60000).toUTCString()):k==='href'?v('/remote.php/dav/spaces/sp/'+encodeURIComponent(r.name)):[]}))};}}
"""

PROBE = r"""
(async()=>{for(let i=0;i<50;i++)await new Promise(r=>Promise.resolve().then(r));
const boxes=document.querySelectorAll('.uf-drive-recent'),box=boxes[0];
const rows=box?walk(box,[]).filter(n=>n.tagName==='button').map(b=>[b.children[0].textContent,b.children.length,b.title]):[];
const texts=box?walk(box,[]).filter(n=>n.tagName==='h3'||n.tagName==='p').map(n=>n.textContent):[];
if(SCENE.click&&box)walk(box,[]).find(n=>n.tagName==='button').click();
console.log(JSON.stringify({boxes:boxes.length,texts,rows,opened,calls}));})();
"""


def run(scene):
    code = STAND_IN.replace('__SCENE__', json.dumps(scene)) + BLOCK + PROBE
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


FILES = [{'id': f'sp$f!{i}', 'name': f'File {i}.xlsx', 'ago': i * 7} for i in range(12)]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class RecentInTheLeftPane(unittest.TestCase):
    def test_normal_ten_newest_first_with_names_only(self):
        shuffled = FILES[5:] + [{'id': 'sp$d!1', 'name': 'A folder', 'ago': 0, 'folder': True}] + FILES[:5]
        out = run({'pane': True, 'token': True, 'answers': [shuffled]})
        self.assertEqual(out['boxes'], 1)
        self.assertEqual(out['texts'], ['Recent'])
        self.assertEqual([r[0] for r in out['rows']], [f'File {i}.xlsx' for i in range(10)])  # folders left out
        self.assertTrue(all(r[1] == 1 for r in out['rows']))  # the name only, no time (owner, 22 December 2026)
        self.assertEqual(out['calls'], [['/remote.php/dav/spaces/', 'REPORT', 'last 7 days']])

    def test_search_widens_until_ten_are_found(self):
        out = run({'pane': True, 'token': True, 'answers': [FILES[:3], FILES[:6], FILES]})
        self.assertEqual([c[2] for c in out['calls']], ['last 7 days', 'last 30 days', 'this year'])
        self.assertEqual(len(out['rows']), 10)

    def test_none_yet(self):
        out = run({'pane': True, 'token': True, 'answers': [[], [], [], []]})
        self.assertEqual(out['texts'], ['Recent', 'No recent files yet.'])
        self.assertEqual(out['rows'], [])

    def test_cannot_load(self):
        for scene in ({'pane': True, 'token': True, 'answers': ['fail']},
                      {'pane': True, 'token': False, 'answers': []}):
            out = run(scene)
            self.assertEqual(out['texts'], ['Recent', 'Recent files could not be loaded.'])

    def test_a_later_window_failing_keeps_what_was_found(self):
        out = run({'pane': True, 'token': True, 'answers': [FILES[:2], 'fail']})
        self.assertEqual(out['texts'], ['Recent'])
        self.assertEqual(len(out['rows']), 2)

    def test_click_opens_drives_own_link_through_window_open(self):
        # window.open is the way Drive's page opens a file in a new window; P277 hands it to the Desk
        # (a file tab on a thin client, a new browser tab on a PC)
        out = run({'pane': True, 'token': True, 'answers': [FILES], 'click': True})
        self.assertEqual(out['opened'], [['https://drive.example.com/f/sp%24f!0', '_blank']])

    def test_not_in_the_file_pickers(self):
        out = run({'pane': True, 'token': True, 'answers': [FILES], 'search': '?embed=true&embed-target=file'})
        self.assertEqual(out['boxes'], 0)
        self.assertEqual(out['calls'], [])


class Pinned(unittest.TestCase):
    def test_only_the_agreed_texts(self):
        shown = set(re.findall(r"\b[a-z]\.textContent='([^']*)'", BLOCK))
        self.assertEqual(shown, {'Recent', 'No recent files yet.', 'Recent files could not be loaded.'})

    def test_no_time_beside_the_names(self):
        # Owner, 22 December 2026: "the time is showing against recent file list. i didn't ask for this."
        self.assertNotIn('uf-when', BLOCK)
        self.assertNotIn('stamp(', BLOCK)
        self.assertNotRegex(BLOCK, r'toLocale(Time|Date)String')

    def test_names_are_text_not_markup(self):
        self.assertNotIn('innerHTML', BLOCK)
        self.assertIn('n.textContent=f.name', BLOCK)

    def test_before_the_open_dialog_block(self):
        # P275's block stays the last one (tests/test_drive_open_dialog.py)
        self.assertLess(_AT, DRIVE.index('/* P275 (owner'))
        self.assertGreater(_AT, DRIVE.index('/* P277 (owner'))

    def test_new_script_name(self):
        config = (ROOT / 'integrations/drive/config/web-with-picker.json').read_text(encoding='utf-8')
        self.assertIn('workspace-20261231-versions.js', config)


if __name__ == '__main__':
    unittest.main()
