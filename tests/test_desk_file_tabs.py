"""P277: tabs for the files open at once (owner, 16 December 2026, agreed table; changed 20 December 2026).

| Situation | What shows | Choices |
| Drive in front | Tab row under the Desk bar: Drive (fixed, first, no ×) · file name · file name… | Click a tab to switch; × closes that file |
| A file opened from Drive | A new tab after Drive; Drive stays Drive | — |
| Closing a file with changes still saving | "Saving… the file closes when it's saved." | Wait |
| One file more than files_open_max (default 8; Drive does not count) | "Close a file first: up to <n> files can be open at once." | Close a tab |
| Ctrl+Tab (Shift: back) | Moves between the tabs (Drive and its files) | — |
| Ctrl + the key above Tab (Shift: back) | The applications, most recent first, in a strip in the middle; Ctrl let go switches | — |

20 December 2026 (owner: "ALL GOES INTO THIS BUILD"): Drive became the fixed first tab, the ▦ tiles went, the limit's
default went from 4 to 8, and Ctrl+PageUp / Ctrl+PageDown replaced Alt+PageUp / Alt+PageDown ("these both will change
with my present request Ctrl+Pg.up/down"); Alt+Tab between the Desk's applications is new. Ctrl+Tab replaced Alt+Tab
on 24 December 2026. From 25 December 2026 (P198, third build): Ctrl+Tab for tabs, Ctrl + the key above Tab for
applications; Ctrl+PageUp / Ctrl+PageDown are the editor's own again.

~~On thin clients only (owner, 18 December 2026: "tabbed editor i asked only in thinstation. looks like
miscommunication. on OS browser dont need it"; answer "A"). On a PC each file opens in a new browser tab: no tab row,
and the keys do nothing in the Desk.~~ Replaced 22 December 2026 (P369 step 1, owner: "editor tabbed view we built for
TC / pl make it default on pc too"): the same tabs on every computer, in the Desk's shared tab row
(tests/test_desk_tabs.py: the row, "Open in its own window" on PCs, Admin's tabs).

The Desk's file-tab model is run in node (the block between P277-MODEL-BEGIN and -END of the Desk page); Drive's half
(integrations/drive/workspace.js) is run in node with a stand-in router; the rest is pinned as text.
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
GLUE = SCRIPT[SCRIPT.index('/* P277-MODEL-END */'):SCRIPT.index('/* P277-SWITCH-BEGIN */')]
SWITCH_MODEL = SCRIPT[SCRIPT.index('/* P277-SWITCH-BEGIN */'):SCRIPT.index('/* P277-SWITCH-END */')]
SWITCH = SCRIPT[SCRIPT.index('/* P277-SWITCH-END */'):SCRIPT.index('/* P236 (owner, 13 December 2026)')]
# P369 step 1: the tab row shared by every application with tabs (drawn there for Drive too)
SHARED = SCRIPT[SCRIPT.index('/* P369 step 1 (owner, 22 and 23 December 2026: "editor tabbed view'):SCRIPT.index('/* Deep links.')]
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
_AT = DRIVE.index('/* P277 (owner, 16 December 2026)')
DRIVE_TABS = DRIVE[_AT:DRIVE.index('\n})();', _AT) + 6]  # this block only (other blocks may follow)
EDITOR = (ROOT / 'integrations/onlyoffice/editor-wopi.ejs').read_text(encoding='utf-8')

A = '/external-onlyoffice/personal/admin/Budget%202027.xlsx?fileId=a%24b%211&contextRouteName=files-spaces-generic'
B = '/external-onlyoffice/personal/admin/Notes.docx?fileId=a%24b%212'
C = '/text-editor/personal/admin/readme.md?fileId=a%24b%213'


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


def tidy(effects):
    """Effects with the frames named, for comparing."""
    return effects


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Model(unittest.TestCase):
    """The Desk's model: which page holds which file, what is shown, what Drive is told."""

    def run_model(self, steps, most=None):
        code = MODEL + r"""
const m=fileTabsModel(MOST),out=[];const name=r=>r&&r.name||r;
const pages={browser:{name:'browser'},p1:{name:'p1'},p2:{name:'p2'},p3:{name:'p3'}};
const clean=fx=>fx.map(x=>{const o=Object.assign({},x);if(o.ref)o.ref=name(o.ref);if(o.file){o.file=o.file.name;}return o;});
const state=()=>({view:m.view,files:m.list().map(f=>[f.name,f.ref&&f.ref.name||null,f.saving,f.closing]),holds:m.holds(),closing:m.closing(),full:m.full()});
for(const [what,...args] of STEPS){let fx;
 if(what==='ask')fx=m.ask(pages[args[0]],args[1],args[2],args[3]===true);
 else if(what==='report')fx=m.report(pages[args[0]],args[1],args[2],args[3]);
 else if(what==='open')fx=m.open(args[0]);
 else fx=m[what](...args);
 if(fx)for(const x of fx)if(x.do==='create')x.file.ref=pages['p'+(m.all().length)]||x.file.ref;
 out.push({fx:fx&&clean(fx),state:state()});}
console.log(JSON.stringify(out));""".replace('STEPS', json.dumps(steps)).replace('MOST', json.dumps(most))
        return node(code)

    def test_file_names_and_keys_come_from_the_editor_address(self):
        out = node(MODEL + "const m=fileTabsModel();console.log(JSON.stringify([m.fileOf(%s),m.fileOf(%s),"
                   "m.fileOf('/files/spaces/personal/admin'),m.fileOf('https://elsewhere.example/external-x/a'),"
                   "m.fileOf('/external-onlyoffice/'),m.fileOf(null)]));" % (json.dumps(A), json.dumps(C)))
        self.assertEqual(out[0], {'key': 'id:a$b!1', 'name': 'Budget 2027.xlsx', 'path': A})
        self.assertEqual(out[1]['name'], 'readme.md')
        self.assertEqual(out[2:], [None, None, None, None])

    def test_one_file_no_row_two_files_each_alive_in_its_own_page(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A, 'saving': False}],
            ['ask', 'p1', False, B],
        ])
        # the browsing page that opened the first file becomes that file's page
        self.assertEqual(out[0]['fx'], [{'do': 'promote', 'ref': 'browser'}, {'do': 'show'}])
        self.assertEqual(out[0]['state']['files'], [['Budget 2027.xlsx', 'browser', False, False]])
        # a second file asked for from inside the first gets a new page; the first is told it opens elsewhere
        self.assertEqual(out[1]['fx'][0], {'do': 'elsewhere', 'ref': 'p1', 'path': B})
        self.assertEqual(out[1]['fx'][1]['do'], 'create')
        self.assertEqual(out[1]['state']['view'], 'id:a$b!2')
        self.assertEqual([f[0] for f in out[1]['state']['files']], ['Budget 2027.xlsx', 'Notes.docx'])

    def test_drive_stays_drive_and_each_file_gets_a_tab_after_it(self):
        # owner, 20 December 2026: Drive is the fixed first tab; a file opened from it opens in a new tab after it
        out = self.run_model([['ask', 'browser', True, A], ['ask', 'browser', True, B]])
        self.assertEqual(out[0]['fx'][0], {'do': 'elsewhere', 'ref': 'browser', 'path': A})
        self.assertEqual([x['do'] for x in out[0]['fx']], ['elsewhere', 'create', 'show'])
        self.assertEqual(out[0]['state']['files'], [['Budget 2027.xlsx', 'p1', False, False]])
        self.assertEqual(out[1]['state']['view'], 'id:a$b!2')
        self.assertEqual([f[0] for f in out[1]['state']['files']], ['Budget 2027.xlsx', 'Notes.docx'])

    def test_a_file_already_open_is_switched_to_never_opened_twice(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['ask', 'p2', False, A],
            ['open', A],
        ])
        self.assertEqual(out[2]['fx'], [{'do': 'elsewhere', 'ref': 'p2', 'path': A}, {'do': 'show', 'focus': True}])
        self.assertEqual(out[2]['state']['view'], 'id:a$b!1')
        self.assertEqual(len(out[3]['state']['files']), 2)
        # its own page asking again for its own file is let through
        again = self.run_model([['report', 'browser', True, False, {'open': True, 'path': A}],
                                ['ask', 'browser', False, A]])
        self.assertEqual(again[1]['fx'], [{'do': 'here', 'ref': 'browser', 'path': A}])

    def test_tabs_switch_by_click_and_keys_drive_first(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['ask', 'p2', False, C],
            ['step', 1], ['step', 1], ['step', -1], ['select', 'browser'], ['step', -1],
            ['select', 'id:a$b!2'], ['select', 'nothing'], ['select', 'all'],
        ])
        views = [o['state']['view'] for o in out]
        # Ctrl+PageDown from the last file goes round to Drive, then the first file
        self.assertEqual(views[2:], ['id:a$b!3', 'browser', 'id:a$b!1', 'browser', 'browser', 'id:a$b!3',
                                     'id:a$b!2', 'id:a$b!2', 'id:a$b!2'])
        self.assertEqual(out[3]['fx'], [{'do': 'show', 'focus': True}])
        self.assertEqual(out[9]['fx'], [])
        self.assertEqual(out[10]['fx'], [], 'the ▦ view is gone')

    def test_keys_need_a_file_besides_drive(self):
        none = self.run_model([['step', 1], ['step', -1]])
        self.assertEqual([o['fx'] for o in none], [[], []])
        one = self.run_model([['report', 'browser', True, False, {'open': True, 'path': A}], ['step', 1], ['step', 1]])
        self.assertEqual([o['state']['view'] for o in one[1:]], ['browser', 'id:a$b!1'])

    def test_close_waits_while_changes_are_saving(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['report', 'p2', False, False, {'open': True, 'path': B, 'saving': True}],
            ['close', 'id:a$b!2'],
            ['report', 'p2', False, False, {'open': True, 'path': B, 'saving': True}],
            ['report', 'p2', False, False, {'open': True, 'path': B, 'saving': False}],
        ])
        self.assertEqual(out[3]['fx'], [{'do': 'save', 'ref': 'p2'}, {'do': 'show'}])
        self.assertTrue(out[3]['state']['closing'])
        self.assertEqual(len(out[4]['state']['files']), 2)
        self.assertEqual(out[5]['fx'], [{'do': 'remove', 'ref': 'p2'}, {'do': 'show'}])
        self.assertEqual(out[5]['state']['files'], [['Budget 2027.xlsx', 'browser', False, False]])
        self.assertFalse(out[5]['state']['closing'])

    def test_close_without_changes_removes_the_page_and_shows_the_neighbour(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['ask', 'p2', False, C],
            ['select', 'id:a$b!2'],
            ['close', 'id:a$b!2'],
            ['select', 'browser'],
            ['close', 'id:a$b!3'],
        ])
        self.assertEqual(out[4]['fx'], [{'do': 'remove', 'ref': 'p2'}, {'do': 'show'}])
        self.assertEqual(out[4]['state']['view'], 'id:a$b!3')   # the tab to its right
        # closing a file while Drive is shown leaves Drive in front
        self.assertEqual(out[6]['state']['view'], 'browser')
        self.assertFalse(out[6]['state']['holds'])

    def test_a_file_closed_inside_its_page_shows_that_place_as_before(self):
        # the only file, no other browsing page: its page becomes the browsing page again (no reload)
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['report', 'browser', False, False, {'open': False, 'path': '', 'at': '/files/spaces/personal/admin'}],
        ])
        self.assertEqual(out[1]['fx'], [{'do': 'demote', 'ref': 'browser'}, {'do': 'show'}])
        self.assertEqual(out[1]['state'], {'view': 'browser', 'files': [], 'holds': False, 'closing': False, 'full': False})
        # with a browsing page already there: the file's page goes and the browsing page goes to that place
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['report', 'p2', False, False, {'open': True, 'path': B}],
            ['report', 'p2', False, True, {'open': False, 'path': '', 'at': '/files/spaces/personal/admin'}],
        ])
        self.assertEqual(out[3]['fx'], [{'do': 'remove', 'ref': 'p2'},
                                        {'do': 'browse', 'path': '/files/spaces/personal/admin'}, {'do': 'show'}])
        self.assertEqual(out[3]['state']['view'], 'browser')

    def test_a_page_that_has_not_opened_its_file_yet_is_not_taken_as_closed(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['report', 'p2', False, False, {'open': False, 'path': '', 'at': '/'}],
        ])
        self.assertEqual(out[2]['fx'], [])
        self.assertEqual(len(out[2]['state']['files']), 2)

    def test_a_browsing_page_opening_a_file_already_open_goes_back(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['report', 'p3', True, False, {'open': True, 'path': A}],
        ])
        self.assertEqual(out[1]['fx'], [{'do': 'leave', 'ref': 'p3'}, {'do': 'show'}])
        self.assertEqual(len(out[1]['state']['files']), 1)

    def test_a_page_whose_file_changed_without_asking_follows_it(self):
        # Drive without its router hook (older or changed ownCloud Web): the tab follows the page, as before P277
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['report', 'browser', False, False, {'open': True, 'path': B}],
        ])
        self.assertEqual(out[1]['state']['files'], [['Notes.docx', 'browser', False, False]])
        self.assertEqual(out[1]['state']['view'], 'id:a$b!2')

    def test_a_file_asked_for_in_a_new_window_gets_its_tab_once_drive_opened_it(self):
        # Drive's Open dialog and P275's recent files open /f/<id> in a new window; Drive hands it to the Desk instead
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, '/f/a%24b%212', True],
            ['report', 'p2', False, False, {'open': False, 'path': '', 'at': '/f/a%24b%212'}],
            ['report', 'p2', False, False, {'open': True, 'path': B}],
            ['ask', 'p2', False, '/f/a%24b%211', True],
            ['report', 'p3', False, False, {'open': True, 'path': A}],
        ])
        self.assertEqual(out[1]['fx'][0]['do'], 'create')                 # a page of its own, nothing told to the asker
        self.assertEqual(len(out[1]['fx']), 2)
        self.assertEqual(len(out[1]['state']['files']), 1)                # no tab until Drive says which file
        self.assertEqual(out[2]['fx'], [])                                # still on Drive's link: waiting
        self.assertEqual(out[3]['state']['files'][1][0], 'Notes.docx')     # its tab, with its name, once opened
        self.assertEqual(out[3]['state']['view'], 'id:a$b!2')
        # a link to a file already open: the new page goes and that file's tab is shown
        self.assertEqual(out[5]['fx'], [{'do': 'remove', 'ref': 'p3'}, {'do': 'show'}])
        self.assertEqual(out[5]['state']['view'], 'id:a$b!1')
        self.assertEqual([f[0] for f in out[5]['state']['files']], ['Budget 2027.xlsx', 'Notes.docx'])

    def test_a_new_window_for_an_editor_address_never_opens_in_the_asking_page(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, A, True],
            ['ask', 'browser', False, B, True],
            ['ask', 'browser', False, '/files/spaces/personal', True],
        ])
        self.assertEqual(out[1]['fx'], [{'do': 'show', 'focus': True}])
        self.assertEqual(out[2]['fx'][0]['do'], 'create')
        self.assertEqual(out[3]['fx'], [])

    def test_a_link_that_opens_no_file_shows_where_drive_went(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, '/f/gone', True],
            ['report', 'p2', False, True, {'open': False, 'path': '', 'at': '/files/spaces/personal/admin'}],
        ])
        self.assertEqual(out[2]['fx'], [{'do': 'remove', 'ref': 'p2'}, {'do': 'browse', 'path': '/files/spaces/personal/admin'},
                                        {'do': 'show'}])
        self.assertEqual(out[2]['state']['view'], 'browser')

    def test_at_the_limit_one_more_is_refused(self):
        D = '/external-onlyoffice/personal/admin/d.docx?fileId=d4'
        E = '/external-onlyoffice/personal/admin/e.xlsx?fileId=e5'
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['ask', 'p2', False, C],
            ['ask', 'p3', False, D],
            ['ask', 'p3', False, E],                    # a fifth from inside a file: not opened, told elsewhere
            ['ask', 'p3', False, '/f/e5', True],        # a fifth from the Open dialog: not opened
            ['open', E],                                # a fifth from a Desk link: not opened
            ['ask', 'p3', False, B],                    # a file already open: still shown (not a new one)
            ['close', 'id:a$b!2'],                      # a tab closed: room again, the notice goes
            ['ask', 'p3', False, E],
        ], most=4)
        self.assertEqual(len(out[3]['state']['files']), 4)
        self.assertFalse(out[3]['state']['full'])
        self.assertEqual(out[4]['fx'], [{'do': 'elsewhere', 'ref': 'p3', 'path': E}, {'do': 'show'}])
        self.assertEqual(len(out[4]['state']['files']), 4)
        self.assertTrue(out[4]['state']['full'])
        self.assertEqual(out[5]['fx'], [{'do': 'show'}])
        self.assertEqual(out[6]['fx'], [{'do': 'show'}])
        self.assertTrue(out[6]['state']['full'])
        self.assertEqual(out[7]['state']['view'], 'id:a$b!2')
        self.assertFalse(out[8]['state']['full'])
        self.assertEqual(out[9]['fx'][1]['do'], 'create')
        self.assertEqual(len(out[9]['state']['files']), 4)

    def test_the_browsing_page_cannot_open_one_more_either(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['ask', 'browser', False, B],
            ['ask', 'p3', True, C],                     # a browsing page asking with two files open and a limit of 2
            ['step', 1],                                # another tab chosen: the notice goes
        ], most=2)
        self.assertEqual(out[2]['fx'], [{'do': 'elsewhere', 'ref': 'p3', 'path': C}, {'do': 'show'}])
        self.assertTrue(out[2]['state']['full'])
        self.assertFalse(out[3]['state']['full'])

    def test_the_limit_is_the_setting_within_its_range(self):
        out = node(MODEL + "console.log(JSON.stringify([fileTabsModel(4).max,fileTabsModel(2).max,fileTabsModel(12).max,"
                   "fileTabsModel(1).max,fileTabsModel(13).max,fileTabsModel('6').max,fileTabsModel(undefined).max]));")
        # default 8 (owner, 20 December 2026; was 4)
        self.assertEqual(out, [4, 2, 12, 8, 8, 8, 8])

    def test_eight_files_by_default_drive_not_counted(self):
        paths = [f'/external-onlyoffice/personal/admin/f{i}.docx?fileId=f{i}' for i in range(9)]
        out = self.run_model([['ask', 'browser', True, p] for p in paths])
        self.assertEqual(len(out[7]['state']['files']), 8)
        self.assertFalse(out[7]['state']['full'])
        self.assertEqual(len(out[8]['state']['files']), 8)
        self.assertTrue(out[8]['state']['full'])

    def test_a_desk_link_to_a_place_shows_the_browsing_page(self):
        out = self.run_model([
            ['report', 'browser', True, False, {'open': True, 'path': A}],
            ['open', '/files/spaces/personal/admin'],
        ])
        self.assertIsNone(out[1]['fx'])
        self.assertEqual(out[1]['state']['view'], 'browser')
        self.assertFalse(out[1]['state']['holds'])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DriveHalf(unittest.TestCase):
    """Drive's page asks the Desk before it opens another file, and passes on the keys and the saving state."""

    def probe(self, scenario, before=''):
        stubs = r"""
const sent=[],listeners={},docListeners={};let path='/files/spaces/personal/admin',search='';
const location={get pathname(){return path;},get search(){return search;},href:'https://drive.example.com/',origin:'https://drive.example.com'};
const guards=[],after=[];let pushed=[];
const router={beforeEach:g=>guards.push(g),afterEach:g=>after.push(g),push:p=>{pushed.push(p);return Promise.resolve();}};
const app={__vue_app__:{config:{globalProperties:{$router:router}}}};
const editorWin={},editorFrame={contentWindow:editorWin},inner={parent:editorWin};
const document={getElementById:id=>id==='owncloud'?app:null,body:{children:[]},documentElement:{},querySelector:()=>null,querySelectorAll:q=>q==='iframe'?[editorFrame]:[],addEventListener:(t,f)=>{docListeners[t]=f;}};
const parent={postMessage:(m,o)=>sent.push([m.type,Object.assign({},m,{source:undefined,type:undefined}),o])};
const opened=[];const window={top:{},parent,__ufFileTabs:false,open:(u,t)=>{opened.push(String(u));return {};}};window.self=window;
window.addEventListener=()=>{};const addEventListener=(t,f)=>{listeners[t]=f;};
const history={back:()=>sent.push(['back'])};
class MutationObserver{observe(){}}const requestAnimationFrame=f=>f();
const timers=[];const setTimeout=(f,ms)=>{timers.push(f);return timers.length;};const intervals=[];const setInterval=(f)=>{intervals.push(f);return 1;};const clearInterval=()=>{};
const desk=d=>listeners.message({origin:'https://erp.example.com',source:parent,data:Object.assign({source:'cloud-desk'},d)});
const office=(src,d)=>listeners.message({origin:'https://office.example.com',source:src,data:Object.assign({source:'cloud-editor-ui'},d)});
const nav=(to,from)=>guards[0]({path:to.split('?')[0],fullPath:to},{matched:from?[1]:[]});
const out={};
"""
        return node(stubs + before + DRIVE_TABS + 'intervals.forEach(f=>f());' + scenario + ';console.log(JSON.stringify(out));')

    def test_nothing_is_held_back_until_the_desk_keeps_tabs(self):
        out = self.probe(f"out.before=nav({json.dumps(A)},true);desk({{type:'file-tabs'}});"
                         f"out.first=nav({json.dumps(A)},false);out.list=nav('/files/spaces/personal',true);"
                         "out.sent=sent.map(s=>s[0]);")
        self.assertTrue(out['before'])
        self.assertTrue(out['first'], 'the first page the router shows is never held back')
        self.assertTrue(out['list'])
        self.assertEqual(out['sent'], ['file', 'file'])

    def test_a_file_is_offered_to_the_desk_and_opened_here_only_when_it_says_so(self):
        out = self.probe(
            "desk({type:'file-tabs'});sent.length=0;"
            f"out.held=nav({json.dumps(A)},true);out.asked=sent.map(s=>[s[0],s[1].path,s[2]]);"
            f"desk({{type:'open-here',path:{json.dumps(A)}}});out.pushed=pushed.slice();"
            f"out.let=nav({json.dumps(A)},true);"
            f"out.held2=nav({json.dumps(B)},true);desk({{type:'open-elsewhere',path:{json.dumps(B)}}});"
            "timers.forEach(f=>f());out.pushed2=pushed.slice();")
        self.assertFalse(out['held'])
        self.assertEqual(out['asked'], [['open-file', A, 'https://erp.example.com']])
        self.assertEqual(out['pushed'], [A])
        self.assertTrue(out['let'])
        self.assertFalse(out['held2'])
        self.assertEqual(out['pushed2'], [A], 'answered elsewhere: not opened here, even after the wait')

    def test_without_an_answer_the_file_opens_here_after_two_seconds(self):
        out = self.probe(f"desk({{type:'file-tabs'}});out.held=nav({json.dumps(A)},true);"
                         "timers.forEach(f=>f());out.pushed=pushed;")
        self.assertFalse(out['held'])
        self.assertEqual(out['pushed'], [A])

    def test_the_same_file_again_is_not_asked_about(self):
        out = self.probe("desk({type:'file-tabs'});path='/external-onlyoffice/personal/admin/x.xlsx';search='?fileId=f1';"
                         "out.same=nav('/external-onlyoffice/personal/admin/x.xlsx?fileId=f1&mode=edit',true);")
        self.assertTrue(out['same'])

    def test_the_answer_to_the_desk_about_unsaved_work(self):
        # P198: a change the editor has not saved, a cell being typed in, text not saved (also in the vault); only in this file
        out = self.probe("const ask=()=>window.__ufUnsaved();const at=p=>{path=p;};const F='/external-onlyoffice/personal/admin/a.xlsx';"
                         "out.list=ask();at(F);out.open=ask();office(editorWin,{type:'saving',value:true});out.saving=ask();"
                         "office(editorWin,{type:'saving',value:false});out.saved=ask();office(editorWin,{type:'typing',value:true});out.typing=ask();"
                         "at('/external-onlyoffice/personal/admin/b.xlsx');out.other=ask();at(F);office({},{type:'typing',value:false});out.stranger=ask();"
                         "office(editorWin,{type:'typing',value:false});out.typed=ask();"
                         "document.querySelector=q=>q.startsWith('#app-save-action')?{}:null;out.sheet=ask();"
                         "at('/text-editor/personal/admin/n.txt');out.text=ask();at('/vault/text-editor/personal/admin/n.txt');out.vault=ask();"
                         "document.querySelector=()=>null;out.textSaved=ask();")
        self.assertEqual(out, {'list': False, 'open': False, 'saving': True, 'saved': False, 'typing': True, 'other': False, 'stranger': True,
                               'typed': False, 'sheet': False, 'text': True, 'vault': True, 'textSaved': False})
        self.assertIn("type:'unsaved',value:!!window.__ufUnsaved?.()", (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8'))

    def test_keys_in_drive_and_the_editors_saving_state_reach_the_desk(self):
        out = self.probe(
            "desk({type:'file-tabs'});path='/external-onlyoffice/personal/admin/x.xlsx';search='?fileId=f1';sent.length=0;"
            "office(editorWin,{type:'saving',value:true});office({},{type:'saving',value:false});"
            "let stopped=0;docListeners.keydown({ctrlKey:true,key:'PageDown',preventDefault(){stopped++;},stopPropagation(){}});"
            "docListeners.keydown({altKey:true,key:'PageDown',preventDefault(){stopped++;},stopPropagation(){}});"
            "docListeners.keydown({altKey:true,ctrlKey:true,key:'PageDown',preventDefault(){stopped++;},stopPropagation(){}});"
            "office(inner,{type:'saving',value:false});"
            "out.sent=sent.map(s=>[s[0],s[1].step||s[1].saving||false]);out.stopped=stopped;")
        # a window that is not inside this page's frames is not listened to; one inside the editor's frame is
        self.assertEqual(out['sent'], [['file', True], ['file', False]])
        self.assertEqual(out['stopped'], 0, 'the page keys are not ours')

    def test_a_new_window_for_a_file_becomes_a_tab_only_with_the_desk(self):
        out = self.probe(
            "window.open('/f/abc','_blank');out.before=opened.slice();sent.length=0;desk({type:'file-tabs'});sent.length=0;"
            "window.open('https://drive.example.com/f/abc','_blank');window.open('/files/spaces/personal','_blank');"
            "window.open('https://elsewhere.example/f/abc','_blank');"
            "out.sent=sent.map(s=>[s[0],s[1].path,s[1].link]);out.opened=opened;"
            "out.helper=typeof window.__ufOpenFile;")
        self.assertEqual(out['before'], ['/f/abc'])                     # without the Desk's file tabs: as before
        self.assertEqual(out['sent'], [['open-file', '/f/abc', True]])
        self.assertEqual(out['opened'], ['/f/abc', '/files/spaces/personal', 'https://elsewhere.example/f/abc'])
        self.assertEqual(out['helper'], 'function')

    def test_the_dialog_inside_drive_hands_the_file_to_drives_page(self):
        out = self.probe("let handed=[];parent.__ufOpenFile=p=>{handed.push(p);return true;};"
                         "window.open('/f/xyz?x=1','_blank');out.handed=handed;out.opened=opened;")
        self.assertEqual(out['handed'], ['/f/xyz?x=1'])
        self.assertEqual(out['opened'], [])

    def test_on_a_pc_each_file_opens_in_a_new_browser_tab_and_this_page_stays(self):
        out = self.probe(
            "desk({type:'new-tabs'});sent.length=0;const t0=timers.length;"
            f"out.first=nav({json.dumps(A)},false);out.list=nav('/files/spaces/personal',true);"
            f"out.held=nav({json.dumps(A)},true);out.held2=nav({json.dumps(C)},true);"
            "out.opened=opened.slice();out.timers=timers.length-t0;out.pushed=pushed.slice();"
            "out.sent=sent.map(s=>s[0]);")
        self.assertTrue(out['first'], 'the first page the router shows is never held back')
        self.assertTrue(out['list'])
        self.assertFalse(out['held'], 'this page stays where it was')
        self.assertFalse(out['held2'])
        self.assertEqual(out['opened'], ['https://drive.example.com' + A, 'https://drive.example.com' + C])
        self.assertEqual(out['timers'], 0, 'nothing waits: no two-second fallback')
        self.assertEqual(out['pushed'], [])
        self.assertNotIn('open-file', out['sent'], 'the Desk is asked nothing')

    def test_on_a_pc_the_same_file_again_stays_in_its_page(self):
        out = self.probe("desk({type:'new-tabs'});path='/external-onlyoffice/personal/admin/x.xlsx';search='?fileId=f1';"
                         "out.same=nav('/external-onlyoffice/personal/admin/x.xlsx?fileId=f1&mode=edit',true);"
                         "out.opened=opened;")
        self.assertTrue(out['same'])
        self.assertEqual(out['opened'], [])

    def test_on_a_pc_a_blocked_new_tab_opens_the_file_here_as_before(self):
        # a browser that blocks the new tab: window.open gives nothing back
        out = self.probe(f"desk({{type:'new-tabs'}});sent.length=0;out.let=nav({json.dumps(A)},true);"
                         "out.sent=sent.map(s=>s[0]);", before="window.open=(u)=>{opened.push(String(u));return null;};")
        self.assertTrue(out['let'], 'blocked: the file opens in this page, as before P277')
        self.assertEqual(out['sent'], [])

    def test_on_a_pc_the_keys_and_new_windows_are_left_to_the_browser(self):
        out = self.probe(
            "desk({type:'new-tabs'});sent.length=0;let stopped=0;"
            "docListeners.keydown({ctrlKey:true,key:'PageDown',preventDefault(){stopped++;},stopPropagation(){}});"
            "docListeners.keydown({ctrlKey:true,key:'Tab',preventDefault(){stopped++;},stopPropagation(){}});"
            "window.open('/f/abc','_blank');"
            "out.sent=sent.map(s=>s[0]);out.stopped=stopped;out.opened=opened;out.helper=window.__ufOpenFile('/f/abc');")
        self.assertEqual(out['sent'], [])
        self.assertEqual(out['stopped'], 0)
        self.assertEqual(out['opened'], ['/f/abc'])
        self.assertFalse(out['helper'])

    def test_the_desks_keys_in_drive(self):
        # P198, 25 December 2026: only once the Desk said that it has them ("keys")
        press = ("docListeners.keydown({ctrlKey:true,key:'Tab',preventDefault(){stopped++;},stopImmediatePropagation(){}});"
                 "docListeners.keydown({key:'F5',preventDefault(){stopped++;},stopImmediatePropagation(){}});"
                 "docListeners.keydown({altKey:true,key:'Tab',preventDefault(){stopped++;},stopImmediatePropagation(){}});"
                 "docListeners.keyup({key:'Control'});docListeners.keyup({key:'Shift'});")
        out = self.probe("desk({type:'file-tabs'});let stopped=0;" + press + "out.before=[tops.length,stopped];desk({type:'keys',on:true});" + press
                         + "out.tops=tops;out.stopped=stopped;", before="const tops=[];window.top.postMessage=(m,o)=>tops.push([m,o]);")
        self.assertEqual(out['before'], [0, 0])
        self.assertEqual(out['tops'], [
            [{'source': 'cloud-desk-keys', 'type': 'key', 'key': 'tab-next'}, 'https://erp.example.com'],
            [{'source': 'cloud-desk-keys', 'type': 'key', 'key': 'ctrl-up'}, 'https://erp.example.com']])
        self.assertEqual(out['stopped'], 2, 'Alt+Tab is not taken')

    def test_file_tabs_win_over_new_tabs(self):
        out = self.probe(f"desk({{type:'file-tabs'}});desk({{type:'new-tabs'}});sent.length=0;out.held=nav({json.dumps(A)},true);"
                         "out.sent=sent.map(s=>s[0]);out.opened=opened;")
        self.assertFalse(out['held'])
        self.assertEqual(out['sent'], ['open-file'])
        self.assertEqual(out['opened'], [])

    def test_the_desk_can_ask_a_page_to_go_back_or_save(self):
        self.assertIn("else if(d.type==='leave-file'&&EDIT.test(location.pathname))history.back();", DRIVE_TABS)
        self.assertIn("else if(d.type==='save-now'&&textUnsaved())document.getElementById('app-save-action')?.click();",
                      DRIVE_TABS)


class DeskGlue(unittest.TestCase):
    def test_file_tabs_on_every_computer(self):
        # P369 step 1 (owner, 22 December 2026: "editor tabbed view we built for TC / pl make it default on pc too");
        # replaces the thin-client-only rule of 18 December 2026 (answer "A"). Not in a file's own window.
        self.assertIn("if(!ownWindow&&app&&DRIVE_AT&&$('ph-filetabs')&&deskTabs){", GLUE)
        self.assertEqual(GLUE.count('var fileTabs=null;'), 1)
        tabs = GLUE[GLUE.index("if(!ownWindow&&app&&DRIVE_AT"):GLUE.index('/* P369 step 1 (the agreed screens, table C)')]
        for part in ("fileTabs={frames:", "deskTabs.add('drive',owner);", "if(d.type==='ready')tell(ref,'file-tabs');",
                     "openIn(path){const effects=model.open(path);"):
            self.assertIn(part, tabs)

    def test_a_pc_is_no_longer_told_to_open_files_in_new_browser_tabs(self):
        # the PC's "new-tabs" (18 December 2026) is replaced; Drive's page still understands it (an older Desk)
        self.assertNotIn("'new-tabs'", SCRIPT)
        self.assertNotIn('}else if(app&&DRIVE_AT){', GLUE)
        # the frame may still open a window of its own
        self.assertIn('allow-popups allow-popups-to-escape-sandbox', SCRIPT)

    def test_the_owner_agreed_text_at_the_limit_with_the_number_from_the_setting(self):
        self.assertIn("note:()=>blocked?BLOCKED:model.full()?'Close a file first: up to '+model.max+' files can be open at once.':model.closing()?NOTE:'',", GLUE)
        self.assertIn("const note=el('span','ph-ftab-note',o.note()||'');", SHARED)
        self.assertIn("const model=fileTabsModel(F.files_open_max)", GLUE)
        self.assertIn('<script id="ph-filetab-data" type="application/json">{{ (file_tabs or {}) | tojson }}</script>', PAGE)
        code = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
        self.assertIn('context.file_tabs = file_tabs.settings()', code)

    def test_the_agreed_texts_and_nothing_else_shown(self):
        self.assertIn("NOTE='Saving… the file closes when it\\'s saved.'", GLUE)
        self.assertIn("el('button','ph-ftab-close','×')", SHARED)  # ×
        # Drive's fixed tab: the application's own name, no ×
        self.assertIn("{key:'browser',label:app.name||'Drive',current:v==='browser',closable:false,", GLUE)
        self.assertIn("if(t.closable){const x=el('button','ph-ftab-close','×');", SHARED)
        # labels read out by screen readers only
        self.assertIn("x.setAttribute('aria-label','Close '+t.label)", SHARED)
        self.assertIn("const owner={label:'Open files',", GLUE)
        self.assertNotIn('innerHTML', GLUE)
        self.assertNotIn('innerHTML', SHARED)
        # the ▦ button and its tiles are gone (owner, 20 December 2026)
        self.assertNotIn("'▦'", SCRIPT)
        self.assertNotIn('ph-filetiles', PAGE)
        self.assertNotIn("'all'", MODEL)

    def test_the_row_shows_whenever_drive_is_in_front(self):
        self.assertIn("const o=owners.get(front),on=!!o&&body.classList.contains('ph-active');row.hidden=!on;body.classList.toggle('ph-filetabs-on',on);", SHARED)
        self.assertIn('.ph-filetabs-on #ph-frames{top:calc(var(--ph-bar) + var(--ph-tabs))}', PAGE)
        self.assertIn('<div id="ph-filetabs" role="tablist" aria-label="Open files" hidden></div>', PAGE)

    def test_the_app_already_in_front_is_known_from_the_start(self):
        # found on the test site (16 December 2026): the Desk opened at "#drive" shows Drive before this block runs;
        # without this the first file's page was hidden as soon as it reported its file
        # P369: the shared row is made before the deep links show an application, and an application that registers
        # its tabs later is painted at once
        self.assertLess(SCRIPT.index('var deskTabs=null;'), SCRIPT.index('/* Deep links.'))
        self.assertIn("deskTabs={add(id,o){owners.set(id,o);paint(false);}", SHARED)

    def test_the_desk_shows_files_through_its_one_show(self):
        self.assertIn("else{if(!(deskTabs&&deskTabs.holds(id)))frameFor(id);", SCRIPT)
        self.assertIn("if(deskTabs)deskTabs.shown(id);for(const h of appShown)", SCRIPT)
        self.assertIn("const tab=deskTabs&&deskTabs.openIn(id,path);if(tab){waiting.delete(id);if(tab==='full')waiting.set(id,{path,tab:true});show(id,push);return;}", SCRIPT)

    def test_sign_out_and_look_reach_every_files_page(self):
        self.assertIn("for(const f of[...frames.values(),...openFileFrames()])if(talks(f)&&tell(f,'unsaved?'))sent++;", SCRIPT)
        self.assertIn("for(const f of[...frames.values(),...openFileFrames()])if(talks(f)&&tell(f,'signout'))leaving.add(f.contentWindow);", SCRIPT)
        self.assertIn("function openFileFrames(){return deskTabs?deskTabs.frames():[];}", GLUE)
        self.assertIn("for(const f of[...frames.values(),...openFileFrames()])sendLook(f);", SCRIPT)
        self.assertIn("else if(!isBrowser&&d.type==='logout'){if(leaving){leaving.delete(e.source);", GLUE)

    def test_drives_notifications_still_reach_the_inbox_while_its_page_holds_a_file(self):
        self.assertIn("if(!frames.has('drive')&&fileTabs&&fileTabs.frames().length)tell(fileTabs.frames()[0],'notifications?');", SCRIPT)
        self.assertIn("else if(!isBrowser&&d.type==='notifications'){answers.notes.set('drive',clean(d.items));appCount('drive',d);}", GLUE)

    def test_only_drives_own_pages_are_listened_to(self):
        self.assertIn("if(e.origin!==DRIVE_AT||e.data?.source!=='cloud-session')return;const b=browser(),ref=[b,...model.frames()].find(f=>f&&f.contentWindow===e.source);if(!ref)return;", GLUE)
        self.assertIn("frame.setAttribute('sandbox',SANDBOX)", GLUE)
        self.assertIn("frame.src=inside(app,f.path)||app.url", GLUE)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_spreadsheet_says_when_a_cell_is_being_typed_in(self):
        part = EDITOR[EDITOR.index('        var cloudCellTyping = function () {'):EDITOR.index('        /* SHEET-VIEW-FILTER-GUARD-BEGIN */')]
        run = lambda states: node("const sent=[],parent={postMessage:m=>sent.push(m.type+' '+m.value)};const window={parent};let cb=null,tick=null,stopped=0;"
                                  "const asc={};const document={querySelector:()=>({contentWindow:{Asc:asc}})},setInterval=f=>{tick=f;return 1;},clearInterval=()=>{stopped++;};"
                                  + part + "cloudCellTyping();tick();asc.editor={asc_registerCallback:(n,f)=>{if(n==='asc_onEditCell')cb=f;}};"
                                  + states + "tick();if(cb)for(const s of [1,2,2,0,0,1])cb(s);console.log(JSON.stringify({sent,stopped}));")
        self.assertEqual(run('asc.c_oAscCellEditorState={editEnd:0,editStart:1};'), {'sent': ['typing true', 'typing false', 'typing true'], 'stopped': 1})
        self.assertEqual(run(''), {'sent': [], 'stopped': 0}, 'a text document has no cells')
        self.assertIn('cloudFileTabKeys();\n            cloudCellTyping();', EDITOR)

    def test_no_page_keys_any_more(self):
        # Ctrl+PageUp / Ctrl+PageDown are the editor's own again (P198, 25 December 2026)
        for text in (SCRIPT, DRIVE_TABS, EDITOR):
            self.assertNotIn("'PageUp'", text)
            self.assertNotIn('cloud-editor-keys', text)
        self.assertIn("step(dir){if(!model.list().length)return false;blocked=false;run(model.step(dir));return true;},", GLUE)

    def test_the_editor_says_when_changes_are_saving(self):
        self.assertIn("window.parent.postMessage({ source: 'cloud-editor-ui', type: 'saving', value: !!event.data }, '*');", EDITOR)
        self.assertIn('"onDocumentStateChange": onDocumentStateChange,', EDITOR)
        self.assertIn('if (!fileInfo.EditNotificationPostMessage) return;', EDITOR)

    def test_the_editors_send_the_keys_to_the_desk(self):
        body = EDITOR[EDITOR.index('var cloudFileTabKeys = function () {'):EDITOR.index('/* SHEET-VIEW-FILTER-GUARD-BEGIN */')]
        self.assertIn('cloudInstallViewFilterGuard();\n            cloudFileTabKeys();', EDITOR)
        self.assertNotIn('spreadsheeteditor', body, 'every editor')

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_editor_keys_only_where_the_desk_has_them(self):
        part = EDITOR[EDITOR.index('/* DESK-KEYS-BEGIN */'):EDITOR.index('/* SHEET-VIEW-FILTER-GUARD-BEGIN */')]
        code = r"""
const out={},mine={},parentWin={};const window={addEventListener:(t,f)=>{mine[t]=f;},parent:parentWin};
const ls={keydown:[],keyup:[]};let posted=[];const w={document:{body:{}},top:{postMessage:m=>posted.push(m)},addEventListener:(t,f)=>ls[t]?.push(f)};
const document={querySelector:()=>({contentWindow:w})},setInterval=f=>{Promise.resolve().then(f);return 1;},clearInterval=()=>{};
PART
cloudFileTabKeys();
const fire=(t,ev)=>{const e=Object.assign({altKey:false,ctrlKey:false,metaKey:false,shiftKey:false,stopped:0,preventDefault(){},stopImmediatePropagation(){this.stopped++;}},ev);for(const f of ls[t])f(e);return e.stopped;};
const all=()=>{posted=[];const stopped=[fire('keydown',{key:'Tab',ctrlKey:true}),fire('keyup',{key:'Control'}),fire('keydown',{key:'PageUp',ctrlKey:true}),fire('keyup',{key:'Control'}),
 fire('keydown',{key:'PageDown',altKey:true}),fire('keyup',{key:'Alt'}),fire('keydown',{key:' ',code:'Space',altKey:true}),fire('keyup',{key:'Alt'}),fire('keydown',{key:'F5'}),fire('keydown',{key:'Tab',altKey:true})];return{stopped,keys:posted.map(m=>m.source+' '+m.type+' '+m.key)};};
setTimeout(()=>{out.pc=all();mine.message({source:{},data:{source:'cloud-desk-tabs',keys:true}});out.stranger=all();
mine.message({source:parentWin,data:{source:'cloud-desk-tabs',keys:true}});out.on=all();console.log(JSON.stringify(out));},0);""".replace('PART', part)
        out = node(code)
        for name in ('pc', 'stranger'):
            self.assertEqual(out[name], {'stopped': [0] * 10, 'keys': []}, name)
        # taken, with the release after it; the page keys and Alt+Tab are not, nor their releases
        self.assertEqual(out['on']['stopped'], [1, 1, 0, 0, 0, 0, 1, 1, 1, 0])
        self.assertEqual(out['on']['keys'], ['cloud-desk-keys key ' + k for k in ('tab-next', 'ctrl-up', 'ctrl-up', 'commands')])

    def test_drive_tells_the_editor_that_the_desk_has_the_keys(self):
        self.assertIn("f.contentWindow?.postMessage({source:'cloud-desk-tabs',keys:true},OFFICE);", DRIVE_TABS)
        self.assertIn("else if(d.type==='keys'){keysOn=d.on===true;tellEditors();}", DRIVE_TABS)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_page_script_and_drive_script_parse(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in (('page.js', SCRIPT), ('drive.js', DRIVE)):
                path = Path(folder) / name
                path.write_text(text, encoding='utf-8')
                done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[:500])


if __name__ == '__main__':
    unittest.main()


def load_file_tabs(singles=None, broken=False):
    import importlib.util, sys, types
    from unittest import mock
    frappe = types.ModuleType('frappe')
    def singles_dict(doctype):
        if broken:
            raise RuntimeError('no such table')
        return dict(singles or {})
    frappe.db = types.SimpleNamespace(get_singles_dict=singles_dict)
    spec = importlib.util.spec_from_file_location('file_tabs_p277', ROOT / 'erpnext_drive_integrations/portal/file_tabs.py')
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'frappe': frappe}):
        spec.loader.exec_module(module)
    return module


class Setting(unittest.TestCase):
    """Files open at once: default 8 (owner, 20 December 2026; was 4), range 2 to 12, checked on save, out of range
    falls back, changes logged."""

    def test_default_and_range(self):
        tabs = load_file_tabs()
        self.assertEqual({k: v[:3] for k, v in tabs.SETTINGS.items()}, {'files_open_max': (8, 2, 12)})
        self.assertEqual(tabs.settings(), {'files_open_max': 8})
        self.assertEqual(load_file_tabs(broken=True).settings(), {'files_open_max': 8})

    def test_a_save_out_of_range_or_not_a_number_is_refused_with_its_code(self):
        tabs = load_file_tabs()
        tabs.check({'files_open_max': 2})
        tabs.check({'files_open_max': '12'})
        tabs.check({'files_open_max': None})
        for value, code in ((1, 'file_tabs_setting_out_of_range'), (13, 'file_tabs_setting_out_of_range'),
                            ('many', 'file_tabs_setting_not_a_number'), (2.5, 'file_tabs_setting_not_a_number'),
                            (True, 'file_tabs_setting_not_a_number')):
            with self.assertRaises(tabs.SettingError) as caught:
                tabs.check({'files_open_max': value})
            self.assertEqual(caught.exception.code, code, value)

    def test_a_stored_value_out_of_range_falls_back_to_the_default(self):
        self.assertEqual(load_file_tabs({'files_open_max': 6}).settings(), {'files_open_max': 6})
        self.assertEqual(load_file_tabs({'files_open_max': 40}).settings(), {'files_open_max': 8})
        self.assertEqual(load_file_tabs({'files_open_max': 'x'}).settings(), {'files_open_max': 8})

    def test_the_settings_screen_checks_on_save_and_logs_changes(self):
        folder = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype/desk_file_tab_settings'
        doc = json.loads((folder / 'desk_file_tab_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(doc['name'], 'Desk File Tab Settings')
        self.assertEqual(doc['issingle'], 1)
        self.assertEqual(doc['track_changes'], 1)
        self.assertEqual([p['role'] for p in doc['permissions']], ['System Manager'])
        field = [f for f in doc['fields'] if f['fieldname'] == 'files_open_max'][0]
        self.assertEqual((field['fieldtype'], field['default']), ('Int', '8'))
        self.assertIn('2 to 12', field['description'])
        code = (folder / 'desk_file_tab_settings.py').read_text(encoding='utf-8')
        self.assertIn('file_tabs.check({key: self.get(key) for key in file_tabs.SETTINGS})', code)

    def test_the_setting_and_its_refusal_codes_are_in_the_readme_and_the_guide(self):
        for path in ('erpnext_drive_integrations/portal/README.md', 'docs/guides/desk-portal.md'):
            text = (ROOT / path).read_text(encoding='utf-8')
            for word in ('files_open_max', 'Desk File Tab Settings', 'file_tabs_setting_out_of_range',
                         'file_tabs_setting_not_a_number'):
                self.assertIn(word, text, path)
