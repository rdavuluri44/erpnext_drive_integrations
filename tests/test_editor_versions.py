"""P61: "Version history" in the editor (owner, 31 December 2026): the versions show in Drive's own tab, never in a new window, and
nothing a person typed is thrown away for it.

The start page's block (VERSIONS-BEGIN to -END), Drive's half and the Desk's model run in node with stand-ins. The same in the real
editor with the real Drive: integrations/onlyoffice/versions_trial.py, run on GitHub. Written with AI assistance (Claude Code).
"""
import json
import re
import shutil
import unittest

from tests.test_desk_file_tabs import A, B, DRIVE, EDITOR, GLUE, MODEL, node

BLOCK = EDITOR[EDITOR.index('/* VERSIONS-BEGIN */'):EDITOR.index('/* VERSIONS-END */')]
_AT = DRIVE.index('(()=>{if(window.__ufVersions)return;')
HALF = DRIVE[_AT:DRIVE.index('\n})();', _AT) + 6]

# An editor: `unsent` changes go to the server when asked (unless `stuck`), `newer` is what Drive does not have yet. The clock is ours.
STAND_IN = r"""
let clock=1000,timers=[];const Date={now:()=>clock},setInterval=(f,ms)=>{const t={f,ms,at:clock+ms};timers.push(t);return t;},clearInterval=t=>{timers=timers.filter(x=>x!==t);};
const later=(f,ms)=>{const t={f:()=>{clearInterval(t);f();},ms,at:clock+ms};timers.push(t);};
const go=ms=>{const end=clock+ms;for(;;){const t=timers.filter(x=>x.at<=end).sort((a,b)=>a.at-b.at)[0];if(!t)break;clock=t.at;t.at+=t.ms;t.f();}clock=end;};
const document={querySelector:()=>null},window={parent:{postMessage(){}}};
const asc={c_oAscAsyncAction:{ForceSaveButton:16,ForceSaveTimeout:17,Save:1},c_oAscError:{ID:{ForceSaveButton:-331,ForceSaveTimeout:-332},Level:{NoCritical:0}}};
const heard={},said=[],E={unsent:false,newer:false,stuck:false,view:false,takes:500,answer:'ok',saves:0};
const tellAll=(n,...a)=>(heard[n]||[]).forEach(f=>f(...a));
const api={asc_registerCallback:(n,f)=>{(heard[n]=heard[n]||[]).push(f);},isDocumentModified:()=>E.unsent,
 asc_Save:auto=>{E.saves++;if(!E.stuck&&E.unsent)later(()=>{if(E.unsent){E.unsent=false;E.newer=true;}},300);},
 forceSave:()=>{if(E.view||!E.newer)return false;E.newer=false;said.push('write');if(E.answer==='nothing newer')return true;
  if(E.answer==='refused'){later(()=>tellAll('asc_onError',-85),100);return true;}
  later(()=>{tellAll('asc_onStartAction',0,16);if(E.answer!=='never')later(()=>{tellAll('asc_onEndAction',0,16);if(E.answer==='failed')tellAll('asc_onError',-331,0);},E.takes);},100);return true;}};
"""


def run(steps):
    return node(STAND_IN + BLOCK + "const press=makeVersions(api,asc,()=>said.push('open'),()=>said.push('sign'));" + steps
                + "console.log(JSON.stringify({said,saves:E.saves,clock,left:timers.length,unsent:E.unsent}));")


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheEditorSavesFirst(unittest.TestCase):
    def test_unsaved_changes_are_saved_and_written_before_the_versions_open(self):
        out = run("E.unsent=true;press();go(250);said.push('still here');go(5000);")
        self.assertEqual(out['said'], ['still here', 'write', 'open'])
        self.assertFalse(out['unsent'])
        self.assertEqual(out['left'], 0, 'no timer stays behind')

    def test_nothing_changed_or_only_looking_opens_at_once(self):
        self.assertEqual(run("press();")['said'], ['open'])
        self.assertEqual(run("E.view=true;E.newer=true;press();")['said'], ['open'])
        self.assertEqual(run("press();")['saves'], 0)

    def test_saved_with_the_server_but_not_in_drive_is_written_first(self):
        self.assertEqual(run("E.newer=true;press();go(3000);")['said'], ['write', 'open'])

    def test_drive_has_everything_already(self):
        out = run("E.newer=true;E.answer='nothing newer';press();go(2500);said.push('waits');go(1500);")
        self.assertEqual(out['said'], ['write', 'waits', 'open'])

    def test_a_write_that_fails_keeps_the_person_in_the_file(self):
        self.assertEqual(run("E.unsent=true;E.answer='failed';press();go(90000);")['said'], ['write'])
        self.assertEqual(run("E.newer=true;E.answer='refused';press();go(90000);")['said'], ['write'])

    def test_asked_again_after_a_failed_write_shows_the_editors_own_sign(self):
        out = run("E.newer=true;E.answer='failed';press();go(5000);press();go(5000);")
        self.assertEqual(out['said'], ['write', 'sign'])

    def test_after_a_later_write_that_worked_the_versions_open_again(self):
        out = run("E.newer=true;E.answer='failed';press();go(5000);tellAll('asc_onStartAction',0,17);tellAll('asc_onEndAction',0,17);press();")
        self.assertEqual(out['said'], ['write', 'open'])

    def test_changes_that_do_not_reach_the_server_open_nothing_ever(self):
        out = run("E.unsent=E.stuck=true;press();go(300000);")
        self.assertEqual(out['said'], [])
        self.assertTrue(out['unsent'], 'the changes are still there')
        self.assertEqual(out['left'], 0, 'given up after a minute')

    def test_an_answer_after_a_minute_does_not_pull_the_person_away(self):
        self.assertEqual(run("E.newer=true;E.takes=70000;press();go(120000);")['said'], ['write'])
        self.assertEqual(run("E.newer=true;E.answer='never';press();go(120000);")['said'], ['write'])

    def test_what_is_typed_during_the_write_is_saved_too(self):
        out = run("E.newer=true;E.takes=2000;press();go(1000);E.unsent=true;go(5000);")
        self.assertEqual(out['said'], ['write', 'open'])
        self.assertFalse(out['unsent'])

    def test_pressed_twice_opens_once(self):
        self.assertEqual(run("E.unsent=true;press();press();go(100);press();go(9000);")['said'], ['write', 'open'])

    def test_every_way_to_version_history_and_only_that(self):
        page = r"""
const did=[],timers=[];const setInterval=f=>{timers.push(f);return timers.length;},clearInterval=()=>{};
const api={forceSave:()=>false,isDocumentModified:()=>false,asc_registerCallback(){}};
const file={hide:()=>did.push('menu hides'),fireEvent:function(n,a){did.push('file '+(a&&a[1]));}};
const left={api,leftMenu:{getMenu:n=>n==='file'?file:null},clickMenuFileItem:(m,a)=>did.push('own '+a)},main={onError:()=>did.push('sign')};
const w={DE:{getController:n=>({LeftMenu:left,Main:main})[n]},Asc:{c_oAscAsyncAction:{},c_oAscError:{ID:{},Level:{}}}};
const document={querySelector:()=>({contentWindow:w})},window={parent:{postMessage:m=>did.push(m)}};
""" + BLOCK + r"""
cloudVersions();timers[0]();
file.fireEvent('item:click',[file,'history',false]);left.clickMenuFileItem('header','history');left.clickMenuFileItem(null,'history');
file.fireEvent('item:click',[file,'saveas',true]);left.clickMenuFileItem(null,'print');file.fireEvent('menu:hide',[file]);
console.log(JSON.stringify(did));"""
        tell = {'source': 'cloud-editor-ui', 'type': 'versions'}
        self.assertEqual(node(page), ['menu hides', tell, tell, tell, 'file saveas', 'own print', 'file undefined'])

    def test_no_new_window_and_no_throwing_away_in_the_page(self):
        history = EDITOR[EDITOR.index('var onRequestHistory = '):EDITOR.index('var onRequestInsertImage')]
        self.assertNotIn('window.open', history + BLOCK)
        self.assertNotIn('undoAllChanges', EDITOR)
        self.assertNotIn('FileVersionUrl', history, 'the page hands on no address')
        self.assertIn('cloudCellTyping();\n            cloudVersions();', EDITOR)
        self.assertIn('fileInfo.FileVersionUrl && !fileInfo.IsAnonymousUser ? onRequestHistory : undefined', EDITOR)


FILE = '/external-onlyoffice/personal/admin/Budget.xlsx?fileId=a%24b%211&view_mode=write'


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DrivesHalf(unittest.TestCase):
    def probe(self, *messages, at=FILE, desk=True):
        path, _, search = at.partition('?')
        return node(r"""
const out=[];let hear=null;const inner={},frame={contentWindow:{}};inner.parent=frame.contentWindow;const other={};
const location={pathname:%s,search:%s,assign:p=>out.push('here '+p)},document={querySelectorAll:()=>[frame]};
const window={__ufOpenFile:%s};const addEventListener=(t,f)=>{hear=f;};
""" % (json.dumps(path), json.dumps('?' + search if search else ''), 'p=>{out.push("desk "+p);return true;}' if desk else '()=>false')
                    + HALF + ''.join('hear(%s);' % m for m in messages) + 'console.log(JSON.stringify(out));')

    GOOD = "{origin:'https://office.example.com',source:frame.contentWindow,data:{source:'cloud-editor-ui',type:'versions'}}"

    def test_in_the_desk_the_desk_is_asked_outside_it_this_page_goes(self):
        self.assertEqual(self.probe(self.GOOD), ['desk /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD, desk=False), ['here /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD.replace('frame.contentWindow', 'inner')), ['desk /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD, at='/vault' + FILE, desk=False), ['here /f/a%24b!1?details=versions'])

    def test_only_the_editor_in_this_page_and_nothing_it_names(self):
        for wrong in (self.GOOD.replace('office.example.com', 'elsewhere.example'), self.GOOD.replace('frame.contentWindow', 'other'),
                      self.GOOD.replace('cloud-editor-ui', 'x'), self.GOOD.replace("'versions'", "'saving'"),
                      "{origin:'https://office.example.com',source:frame.contentWindow,data:null}"):
            self.assertEqual(self.probe(wrong), [], wrong)
        named = self.GOOD.replace("type:'versions'", "type:'versions',id:'other',path:'https://elsewhere.example/'")
        self.assertEqual(self.probe(named), ['desk /f/a%24b!1?details=versions'])

    def test_only_on_a_file_open_in_an_editor(self):
        for place in ('/files/spaces/personal/admin?fileId=a%24b%211', '/text-editor/personal/a.md?fileId=a%24b%211', FILE.split('?')[0],
                      '/external-onlyoffice/a.xlsx?fileId=', '/external-onlyoffice/a.xlsx?fileId=a%0Ab', '/external-onlyoffice/a.xlsx?fileId=' + 'x' * 301):
            self.assertEqual(self.probe(self.GOOD, at=place, desk=False), [], place)

    def test_no_window_is_opened(self):
        self.assertNotIn('window.open', HALF)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheDesk(unittest.TestCase):
    V = '/f/a%24b!1?details=versions'

    def ask(self, *paths, link='true'):
        return node(MODEL + "const m=fileTabsModel(2),p={},b={},out=[];m.report(b,true,true,{open:true,path:%s});m.ask(p,false,%s,true);" % (json.dumps(A), json.dumps(B))
                    + ''.join("{const fx=m.ask(p,false,%s,%s);out.push([fx.map(x=>[x.do,x.path||null]),m.view,m.all().length]);}" % (json.dumps(x), link) for x in paths)
                    + "console.log(JSON.stringify(out));")

    def test_the_versions_show_in_drives_own_tab_and_the_files_stay_open(self):
        # also with as many files open as may be: no tab is made for it
        self.assertEqual(self.ask(self.V), [[[['browse', self.V], ['show', None]], 'browser', 2]])

    def test_nothing_else_slips_through(self):
        for path in ('/f/abc?details=sharing', '/f/abc?details=versions&x=1', '/f/abc?x=1&details=versions', '/f/abc?details=versions%20', '/f/abc?Details=versions'):
            fx = self.ask(path)[0]
            self.assertNotIn('browse', [f[0] for f in fx[0]], path)
        for path in ('https://elsewhere.example/f/abc?details=versions', '//elsewhere.example/f/abc?details=versions', '/f/a/b?details=versions', '/f/?details=versions', '/files/x?details=versions', 7):
            self.assertEqual(self.ask(path)[0][0], [], path)

    def test_what_followed_the_id_of_a_plain_link_is_dropped_as_before(self):
        said = node(MODEL + "const m=fileTabsModel();console.log(JSON.stringify([m.linkOf('/f/abc?openWithDefaultApp=true'),m.linkOf('/f/abc?details=versions')]));")
        self.assertEqual(said, [{'key': 'link:abc', 'name': '', 'path': '/f/abc'},
                                {'key': 'versions:abc', 'name': '', 'path': '/f/abc?details=versions', 'versions': True}])

    def test_drives_page_is_made_when_it_is_not_there_yet_and_only_at_drives_address(self):
        self.assertIn("let b=browser();if(b)tell(b,'open',{path:x.path});else if((b=frameFor('drive')))b.src=inside(app,x.path)||app.url;", GLUE)
        self.assertTrue(re.search(r"if\(e\.origin!==DRIVE_AT\|\|e\.data\?\.source!=='cloud-session'\)return;", GLUE))


if __name__ == '__main__':
    unittest.main()
