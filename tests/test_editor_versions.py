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

# The editor's server, one Drive, this person and "they", somebody else in the same file. As in the server's source: a change is confirmed first and noted a
# moment later; each question gets one answer; the end of every write goes to everybody; a failed write is repeated at the next question and answered without a
# time. Times are whole seconds. `said` holds what is seen: 'error' is the editor's own, 'sign' the one we ask it for. The clock is ours.
STAND_IN = r"""
let clock=1000000,timers=[];const real=globalThis.Date;class Date extends real{static now(){return clock;}}
const setInterval=(f,ms)=>{const t={f,ms,at:clock+ms};timers.push(t);return t;},clearInterval=t=>{timers=timers.filter(x=>x!==t);};
const later=(f,ms)=>{const t={f:()=>{clearInterval(t);f();},ms,at:clock+ms};timers.push(t);return t;};
const go=ms=>{const end=clock+ms;for(;;){const t=timers.filter(x=>x.at<=end).sort((a,b)=>a.at-b.at)[0];if(!t)break;clock=t.at;t.at+=t.ms;t.f();}clock=end;};
const document={querySelector:()=>null},window={parent:{postMessage(){}}};
const asc={c_oAscAsyncAction:{ForceSaveButton:16,ForceSaveTimeout:17,Save:1,Disconnect:21},c_oAscError:{ID:{ForceSaveButton:-331,ForceSaveTimeout:-332},Level:{NoCritical:0}}};
const heard={},said=[],E={unsent:false,stuck:false,view:false,slow:100,takes:500,gap:20,drive:true,mute:false,shut:false,refuse:false,saves:0,closes:0,cell:'',asked:0,writes:0};
const tellAll=(n,...a)=>(heard[n]||[]).forEach(f=>f(...a)),now=()=>Math.floor(clock/1000)*1000;
class Socket{constructor(){this.any=[];this.l={};this.up=true;}prependAny(f){this.any.unshift(f);}on(n,f){(this.l[n]=this.l[n]||[]).push(f);}
 emit(n,d){if(d.type==='forceSaveStart')question();}onconnect(){}onevent(p){const a=p.data;for(const f of this.any)f(...a);editor(a[1]);}fire(n){(this.l[n]||[]).forEach(f=>f());}}
let sock=new Socket(),rec=null,last=-2,newestSeen=-1,long=null;
const send=(d,at=0)=>{const deliver=()=>{if(sock.up)sock.onevent({data:['message',JSON.parse(JSON.stringify(d))]});};at?later(deliver,at):deliver();};
/* the server */
const note=t=>{rec={time:t,started:false,ended:false,failed:false};};
const write=(r,type)=>{r.started=true;E.writes++;said.push('write');later(()=>end(r,type),E.takes);};
const end=(r,type)=>{const ok=E.drive;if(rec===r){r.ended=ok;r.started=ok;r.failed=!ok;}send({type:'forceSave',messages:{type,time:r.time,success:ok}});};
const question=()=>{E.asked++;if(E.mute)return;const r=rec,at=E.slow;later(()=>{const say=m=>send({type:'forceSaveStart',messages:m}),r=rec;
 if(E.refuse)return say({code:5,time:null});if(E.shut)return say({code:0,time:null});if(!r||r.ended||r.started)return say({code:4,time:null});
 if(r.failed){E.writes++;said.push('repeat');later(()=>{end(r,1);say({code:0,time:null});},E.takes);return;}
 say({code:0,time:r.time});write(r,1);},at);};
const auto=()=>{if(!rec||rec.started||rec.ended)return;send({type:'forceSave',messages:{type:2,time:rec.time,start:true}});write(rec,2);};
const they={type(){const t=now();send({type:'saveChanges',changes:[{time:t}]});note(t);},press(){if(rec&&!rec.started&&!rec.ended)write(rec,1);}};
/* ONLYOFFICE's page */
const editor=d=>{const m=d.messages;if(d.type==='forceSaveStart'){if(!m.code){last=m.time;clearInterval(long);long=later(()=>said.push('false error'),900000);}else if(m.code!==4)tellAll('asc_onError',-85,0);}
 if(d.type==='forceSave'&&!m.start&&m.type===1&&last===m.time&&long){clearInterval(long);long=null;if(!m.success){said.push('error');tellAll('asc_onError',-331,0);}}
 if(d.type==='forceSave'&&m.type===2&&m.success===false){said.push('error');tellAll('asc_onError',-332,0);}
 for(const c of d.changes||[])newestSeen=Math.max(newestSeen,c.time);if(d.type==='unSaveLock')newestSeen=Math.max(newestSeen,d.time);};
const type=()=>{E.unsent=true;};
const api={asc_registerCallback:(n,f)=>{(heard[n]=heard[n]||[]).push(f);},isDocumentModified:()=>E.unsent,
 asc_getCellEditMode:()=>!!E.cell,asc_closeCellEditor:()=>{E.closes++;if(E.cell!=='wrong'){E.cell='';type();}},
 asc_Save:()=>{E.saves++;if(E.stuck||E.saving)return;E.saving=true;later(()=>{E.saving=false;if(!sock.up)return;E.unsent=false;const t=now();send({type:'unSaveLock',time:t});later(()=>note(t),E.gap);},300);},
 forceSave:()=>{if(E.view||last>=newestSeen)return false;last=newestSeen;sock.emit('message',{type:'forceSaveStart'});return true;}};
const saved=()=>{type();api.asc_Save();go(400);};
const line=on=>{sock.up=on;tellAll(on?'asc_onEndAction':'asc_onStartAction',0,21);if(on)send({type:'auth'});else sock.fire('disconnect');};
"""


def run(steps, before='', late=False):
    """`before`: what was changed before this person came. `late`: our page began to listen only after the connection was made."""
    come = "sock.onconnect();if(rec)send({type:'authChanges',changes:[{time:rec.time}]});send({type:'auth'});"
    listen = "const v=makeVersions();v.listen(Socket);"
    return node(STAND_IN + BLOCK + before + (come + listen if late else listen + come)
                + "const press=v.ready(api,asc,()=>said.push('open'),()=>said.push('sign'));" + steps
                + "console.log(JSON.stringify({said,saves:E.saves,asked:E.asked,left:timers.length,unsent:E.unsent,closes:E.closes}));")


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheEditorSavesFirst(unittest.TestCase):
    def said(self, steps, want, **how):
        out = run(steps, **how)
        self.assertEqual(out['said'], want, steps)
        return out

    def test_unsaved_changes_are_saved_and_written_before_the_versions_open(self):
        out = self.said("type();press();go(250);said.push('still here');go(5000);", ['still here', 'write', 'open'])
        self.assertFalse(out['unsent'])
        self.assertEqual(out['left'], 0, 'no timer stays behind')

    def test_a_file_nobody_changed_opens_as_soon_as_the_server_says_so(self):
        self.said("press();go(600);", ['open'])

    def test_a_reader_is_never_asked_for(self):
        out = self.said("E.view=true;press();", ['open'], before="note(now());")
        self.assertEqual([out['asked'], out['saves']], [0, 0])
        out = self.said("E.view=true;they.type();press();", ['open'])
        self.assertEqual(out['asked'], 0, 'the server refuses such a question with an error')

    def test_saved_with_the_server_but_not_in_drive_is_written_first(self):
        self.said("saved();press();go(3000);", ['write', 'open'])

    def test_the_question_that_comes_before_the_server_has_noted_the_change(self):
        # the old change is in Drive; the new one is confirmed, and noted only two seconds later
        self.said("saved();auto();go(2000);E.gap=2000;type();press();go(9000);", ['write', 'write', 'open'])
        self.said("saved();E.gap=2000;go(3000);type();press();go(12000);", ['write', 'write', 'open'])

    def test_what_is_in_drive_already_is_asked_once_and_opens(self):
        self.assertEqual(self.said("saved();auto();go(4000);press();go(600);", ['write', 'open'])['asked'], 1)

    def test_a_second_press_asks_again_though_nothing_is_new(self):
        out = self.said("saved();press();go(3000);press();go(600);", ['write', 'open', 'open'])
        self.assertEqual(out['asked'], 2)

    def test_a_write_that_fails_keeps_the_person_in_the_file(self):
        self.said("type();E.drive=false;press();go(90000);", ['write', 'error'])
        self.said("saved();E.refuse=true;press();go(90000);", [])     # the editor shows its own error for a refusal (asc_onError)
        self.said("saved();they.press();E.drive=false;press();go(90000);", ['write', 'sign'])

    def test_a_newer_write_that_fails_says_nothing_about_ours(self):
        self.said("saved();E.takes=4000;press();go(1500);they.type();send({type:'forceSave',messages:{type:2,time:now(),success:false}});go(500);said.push('waits');go(4000);",
                  ['write', 'error', 'waits', 'open'])

    def test_changes_that_do_not_reach_the_server_open_nothing_ever(self):
        out = self.said("type();E.stuck=true;press();go(300000);", ['sign'])
        self.assertTrue(out['unsent'], 'the changes are still there')
        self.assertEqual(out['left'], 0, 'given up after a minute')

    def test_a_long_write_opens_nothing_early_and_shows_no_false_error(self):
        self.said("saved();E.takes=40000;press();go(39000);said.push('waits');go(3000);", ['write', 'waits', 'open'])
        self.said("saved();E.takes=70000;press();go(120000);", ['write'])
        self.said("saved();E.takes=70000;auto();press();go(120000);", ['write'])

    def test_an_automatic_write_whose_end_never_comes_is_excused_once(self):
        # the server's converter died: the second press says so
        self.said("saved();E.takes=1e9;auto();press();go(70000);said.push('again');press();go(70000);", ['write', 'again', 'sign'])
        self.said("saved();E.takes=1e9;press();go(70000);said.push('again');press();go(70000);", ['write', 'again', 'sign'])

    def test_a_good_end_in_the_last_moment_of_the_minute_opens(self):
        for ms in range(59300, 60200, 50):       # around the minute; each opens, or stays without a false error
            out = run("saved();E.takes=%d;press();go(90000);" % ms)
            self.assertNotIn('sign', out['said'], ms)
        self.assertIn('open', run("saved();E.takes=59300;press();go(90000);")['said'])

    def test_a_slow_write_while_a_colleague_types_all_the_time(self):
        # never before the write has ended, no error, no second question
        out = self.said("const more=setInterval(()=>they.type(),700);saved();E.takes=20000;press();go(19500);said.push('waits');go(2000);clearInterval(more);", ['write', 'waits', 'open'])
        self.assertEqual(out['asked'], 1)
        self.said("const more=setInterval(()=>they.type(),700);saved();E.takes=70000;press();go(80000);clearInterval(more);", ['write'])

    def test_a_colleagues_write_that_has_our_change_is_waited_for(self):
        self.said("saved();E.takes=25000;they.press();press();go(24000);said.push('waits');go(3000);", ['write', 'waits', 'open'])
        self.said("saved();E.takes=25000;auto();press();go(24000);said.push('waits');go(3000);", ['write', 'waits', 'open'])
        # its end is never heard: not certain, so nothing opens, however long this person has been here
        self.said("go(100000);saved();rec.started=true;press();go(90000);", ['sign'])

    def test_no_answer_is_not_taken_for_a_yes(self):
        self.said("saved();E.mute=true;press();go(120000);", ['sign'])
        self.said("saved();E.slow=20000;press();go(19000);said.push('waits');go(4000);", ['waits', 'write', 'open'])

    def test_an_answer_without_a_time_and_without_an_end_proves_nothing(self):
        out = self.said("saved();E.shut=true;press();go(120000);", ['sign'])
        self.assertEqual(out['left'], 0, "and the editor's timer of 15 minutes never starts")
        self.said("saved();E.shut=true;press();go(5000);E.shut=false;go(5000);", ['write', 'open'])

    def test_a_failed_write_repeated_by_the_server_opens_once_it_is_written(self):
        out = self.said("saved();E.drive=false;auto();go(4000);E.drive=true;press();go(2000);said.push('later');go(900001);", ['write', 'error', 'repeat', 'open', 'later'])
        self.assertEqual(out['left'], 0)

    def test_the_repeated_write_fails_again_then_drive_comes_back(self):
        self.said("saved();E.drive=false;auto();go(4000);press();go(4000);press();go(4000);E.drive=true;press();go(4000);said.push('later');go(900001);",
                  ['write', 'error', 'repeat', 'sign', 'repeat', 'sign', 'repeat', 'open', 'later'])
        # the answer comes only after we have given up: the editor still shows no false "Saving"
        self.said("saved();E.drive=false;auto();go(4000);E.takes=70000;press();go(90000);E.takes=500;E.drive=true;press();go(4000);said.push('later');go(900001);",
                  ['write', 'error', 'repeat', 'sign', 'repeat', 'open', 'later'])

    def test_a_change_from_before_this_person_came(self):
        old = "note(now());rec.started=rec.ended=true;clock+=600000;"
        # written long ago, the colleague is still there: at once for whoever has been in the file for half a minute, others wait for the rest of it
        self.said("go(31000);press();go(600);", ['open'], before=old)
        self.said("go(5000);press();go(24000);said.push('waits');go(3000);", ['waits', 'open'], before=old)
        # not written yet: we ask for it
        self.said("press();go(2000);", ['write', 'open'], before="note(now());clock+=60000;")
        # a write that began before and ends while we wait: opened then; one that lasts longer is the one thing not known
        running = "note(now());rec.started=true;const r=rec;clock+=5000;"
        self.said("later(()=>end(r,1),12000);press();go(11000);said.push('waits');go(2000);", ['waits', 'open'], before=running)
        self.said("later(()=>end(r,1),50000);press();go(29000);said.push('waits');go(3000);", ['waits', 'open'], before=running)

    def test_our_page_listened_too_late_to_know_what_was_changed_before(self):
        self.said("press();go(29000);said.push('waits');go(3000);", ['waits', 'open'], late=True)
        self.said("saved();press();go(3000);", ['write', 'open'], late=True)

    def test_what_is_typed_during_the_write_is_saved_too(self):
        out = self.said("saved();E.takes=2000;press();go(1000);type();go(9000);", ['write', 'write', 'open'])
        self.assertFalse(out['unsent'])

    def test_a_change_in_the_second_of_the_write(self):
        # saved by the editor itself while the write runs, with the same time as the write
        mine = "const t=now();send({type:'unSaveLock',time:t});note(t);"
        self.said("saved();E.takes=300;press();go(350);const w=rec.time;" + mine + "said.push(rec.time===w);go(9000);", ['write', True, 'write', 'open'])
        self.said("saved();E.takes=5000;press();go(3000);" + mine + "go(9000);", ['write', 'write', 'open'])

    def test_pressed_twice_opens_once(self):
        self.said("type();press();press();go(100);press();go(9000);", ['write', 'open'])

    def test_the_editors_own_question_is_answered_first(self):
        # as if its Save wrote to Drive: that is off with us, but answers carry no number
        out = self.said("saved();E.slow=2000;api.forceSave();press();go(1500);said.push(E.asked);go(9000);", [1, 'write', 'open'])
        self.assertEqual(out['asked'], 2)
        # a repeated write that the editor itself asked for keeps ONLYOFFICE's answer
        out = run("saved();E.drive=false;auto();go(4000);E.drive=true;last=-2;api.forceSave();go(2000);")
        self.assertEqual(out['left'], 1)

    def test_a_lost_line_keeps_the_person_in_the_file(self):
        for steps in ("type();press();line(false);go(90000);", "saved();E.takes=5000;press();go(1000);line(false);go(90000);", "saved();line(false);press();go(90000);",
                      "saved();press();tellAll('asc_onCoAuthoringDisconnect',true);go(90000);"):
            self.assertNotIn('open', run(steps)['said'], steps)
        self.said("saved();line(false);press();go(500);line(true);press();go(5000);", ['write', 'open'])
        self.said("line(false);E.view=true;press();", ['open'], before='E.view=true;')
        # it was written while the line was away: not known, so it waits like somebody who has just come
        self.said("saved();E.takes=1000;auto();go(200);line(false);go(3000);line(true);press();go(29000);said.push('waits');go(4000);", ['write', 'waits', 'open'])

    def test_an_open_cell_is_closed_once_and_a_wrong_formula_stays(self):
        self.assertEqual(self.said("E.cell='text';press();go(9000);", ['write', 'open'])['closes'], 1)
        out = self.said("E.cell='wrong';press();go(90000);", [])
        self.assertEqual([out['closes'], out['left']], [1, 0])
        out = self.said("saved();E.takes=3000;press();go(1000);E.cell='text';go(90000);", ['write'])
        self.assertEqual(out['closes'], 0, 'somebody who types on is not taken away')

    def test_every_way_to_version_history_and_only_that(self):
        page = r"""
const did=[],timers=[];const setInterval=f=>{timers.push(f);return timers.length;},clearInterval=()=>{};
const api={forceSave:()=>false,isDocumentModified:()=>false,asc_registerCallback(){}};
const file={hide:()=>did.push('menu hides'),fireEvent:function(n,a){did.push('file '+(a&&a[1]));}};
const left={api,leftMenu:{getMenu:n=>n==='file'?file:null},clickMenuFileItem:(m,a)=>did.push('own '+a)},main={onError:()=>did.push('sign')};
const hooked={prototype:{emit(){},onevent(){},onconnect(){}}},was=hooked.prototype.onevent;
const w={require:Object.assign(()=>({Socket:hooked}),{defined:n=>n==='socketio'}),DE:{getController:n=>({LeftMenu:left,Main:main})[n]},Asc:{c_oAscAsyncAction:{},c_oAscError:{ID:{},Level:{}}}};
const document={querySelector:()=>({contentWindow:w})},window={parent:{postMessage:m=>did.push(m)}};
""" + BLOCK + r"""
cloudLine();timers[0]();cloudVersions();timers[1]();
file.fireEvent('item:click',[file,'history',false]);left.clickMenuFileItem('header','history');left.clickMenuFileItem(null,'history');
file.fireEvent('item:click',[file,'saveas',true]);left.clickMenuFileItem(null,'print');file.fireEvent('menu:hide',[file]);
did.push(hooked.prototype.onevent!==was);console.log(JSON.stringify(did));"""
        tell = {'source': 'cloud-editor-ui', 'type': 'versions'}
        self.assertEqual(node(page), ['menu hides', tell, tell, tell, 'file saveas', 'own print', 'file undefined', True])

    def test_no_new_window_and_no_throwing_away_in_the_page(self):
        history = EDITOR[EDITOR.index('var onRequestHistory = '):EDITOR.index('var onRequestInsertImage')]
        self.assertNotIn('window.open', history + BLOCK)
        self.assertNotIn('undoAllChanges', EDITOR)
        self.assertIn('new DocsAPI.DocEditor("iframeEditor", config);\n            cloudLine();', EDITOR)
        self.assertNotIn('FileVersionUrl', history, 'the page hands on no address')
        self.assertIn('cloudCellTyping();\n            cloudVersions();', EDITOR)
        self.assertIn('fileInfo.FileVersionUrl && !fileInfo.IsAnonymousUser ? onRequestHistory : undefined', EDITOR)


FILE = '/external-onlyoffice/personal/admin/Budget.xlsx?fileId=a%24b%211&view_mode=write'


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DrivesHalf(unittest.TestCase):
    def probe(self, *messages, at=FILE, desk=True, answers=(), after=''):
        path, _, search = at.partition('?')
        return node(r"""
const out=[];let hear=null;const inner={},frame={contentWindow:{}};inner.parent=frame.contentWindow;const other={};
const localStorage={'oc_oAuth.user:x':'{"access_token":"t"}'},sessionStorage={},answers=%s,setTimeout=f=>{out.push('waits');clock+=500;f();},AbortSignal={timeout:ms=>ms};let clock=0;const Date={now:()=>clock};
const fetch=async(url,o)=>{const s=answers.shift()||207;if(s==='hangs'){clock+=o.signal;throw Object.assign(new Error(''),{name:'TimeoutError'});}if(s==='gone')throw new TypeError('');if(out.asked!==url){out.asked=url;}return{status:s===425?207:s,text:async()=>s===425?'<d:status>HTTP/1.1 425 TOO EARLY</d:status>':'<d:status>HTTP/1.1 200 OK</d:status>'};};
const location={pathname:%s,search:%s,href:'at',assign:p=>out.push('here '+p)},document={querySelectorAll:()=>[frame]};
const window={__ufOpenFile:%s};const addEventListener=(t,f)=>{hear=f;};
""" % (json.dumps(list(answers)), json.dumps(path), json.dumps('?' + search if search else ''), 'p=>{out.push("desk "+p);return true;}' if desk else '()=>false')
                    + HALF + ''.join('hear(%s);' % m for m in messages) + after + 'await0();function await0(){let n=0;const f=()=>{if(++n<900)Promise.resolve().then(f);else console.log(JSON.stringify(out));};f();}')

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

    def test_waits_while_drive_still_checks_the_file(self):
        self.assertEqual(self.probe(self.GOOD, answers=[425, 425]), ['waits', 'waits', 'desk /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD, answers=[403]), ['desk /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD, answers=[425] * 99).count('waits'), 60, 'half a minute, then it goes on')
        self.assertEqual(self.probe(self.GOOD, answers=[425], after="location.href='elsewhere';"), ['waits'], 'the person went somewhere else')
        self.assertEqual(self.probe(self.GOOD, answers=['hangs', 425]), ['waits', 'waits', 'desk /f/a%24b!1?details=versions'], 'one request that hangs holds nothing up')
        self.assertEqual(self.probe(self.GOOD, answers=['hangs'] * 99), ['waits'] * 6 + ['desk /f/a%24b!1?details=versions'], 'half a minute for all of them together')
        self.assertEqual(self.probe(self.GOOD, answers=['gone']), ['desk /f/a%24b!1?details=versions'])
        self.assertEqual(self.probe(self.GOOD, self.GOOD), ['desk /f/a%24b!1?details=versions'], 'told twice, shown once')

    def test_somebody_who_types_on_during_the_wait_is_not_taken_away(self):
        for what in ('typing', 'saving'):
            on = self.GOOD.replace("type:'versions'", f"type:'{what}',value:true")
            for desk in (True, False):
                self.assertEqual(self.probe(self.GOOD, on, answers=[425], desk=desk), ['waits'], what)
                self.assertEqual(self.probe(self.GOOD, on, self.GOOD, answers=[425, 425], desk=desk)[-1], ('desk' if desk else 'here') + ' /f/a%24b!1?details=versions', 'the next press works at once')
            self.assertEqual(self.probe(self.GOOD, on.replace('value:true', 'value:false'), answers=[425]), ['waits', 'desk /f/a%24b!1?details=versions'])
            self.assertEqual(self.probe(self.GOOD, on.replace('frame.contentWindow', 'other'), answers=[425]), ['waits', 'desk /f/a%24b!1?details=versions'])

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

    def test_drives_page_is_loaded_there_when_it_is_not_ready_yet_and_only_at_drives_address(self):
        self.assertIn("if(b&&up.has(b))tell(b,'open',{path:x.path});else{const f=b||frameFor('drive');if(f)f.src=inside(app,x.path)||app.url;}", GLUE)
        self.assertTrue(re.search(r"if\(e\.origin!==DRIVE_AT\|\|e\.data\?\.source!=='cloud-session'\)return;", GLUE))


if __name__ == '__main__':
    unittest.main()
