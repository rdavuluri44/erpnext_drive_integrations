"""The Desk's "Report error" (docs/guides/report-error.md; the block P107 of www/place_holder.html): who sends, what the person reads, and that
one press is one report. The script that stands in the page runs in Node.js. Written with AI assistance (Claude)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from tests import desk_notices_page as shared
from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
MODEL = PAGE[PAGE.index('/* P107-MODEL-BEGIN */'):PAGE.index('/* P107-MODEL-END */')]
RULES = json.loads((ROOT / 'erpnext_drive_integrations/error_reports/grey.json').read_text(encoding='utf-8'))

STAND_IN = """
const out={said:[],sent:[],took:[],waiting:[],late:[]},LATER=[];let SEEN=true,T=0,ANSWER=()=>({ok:true,case:'D-1042'}),HOST=null,N=0;
const it=deskReporting({host:()=>HOST,open:async r=>{out.sent.push(r);return ANSWER(r);},id:()=>String(++N).repeat(32),now:()=>T,later:(f,ms)=>LATER.push([ms,f]),waiting:n=>out.waiting.push(n),late:(id,t)=>out.late.push(t)});
const WHAT={page:'www.admin_alerts',code:'SERVER_ERROR',message:'This page did not open. Nothing was changed.'},PLACE={all:true,boxes:[],labels:[],names:['First Person']};
const press=()=>it.press(WHAT,PLACE,t=>{out.said.push(t);return SEEN;}),settle=()=>new Promise(r=>setTimeout(r,5));
const next=async()=>{const[ms,f]=LATER.shift();T+=ms;f();await settle();return ms;};
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Report(unittest.TestCase):
    def run_it(self, scenario):
        done = subprocess.run(['node', '-e', MODEL + STAND_IN + '(async()=>{' + scenario + 'console.log(JSON.stringify(out));})();'], capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:2000])
        return json.loads(done.stdout)

    def test_without_a_client_the_desk_sends_it_itself(self):
        out = self.run_it('await press();')
        self.assertEqual(out['said'], ['Sent. Case D-1042.'])
        # exactly what the ERP takes: no picture, no names, no places
        from erpnext_drive_integrations.error_reports import rules
        self.assertEqual(rules.check(out['sent'][0])['letter'], 'D')

    def test_a_client_takes_it_and_says_what_became_of_it(self):
        out = self.run_it("HOST={take:async c=>{out.took.push(c);return true;}};await press();it.state('1'.repeat(32),'waiting');it.state('1'.repeat(32),'sent','W-7');it.state('1'.repeat(32),'waiting');it.state('x','sent','W-8');")
        self.assertEqual((out['sent'], out['said'], out['waiting']), ([], ['Will be sent.', 'Sent. Case W-7.'], [1, 0]))
        self.assertEqual((out['took'][0]['all'], out['took'][0]['names'], out['took'][0]['id']), (True, ['First Person'], '1' * 32))

    def test_a_client_that_cannot_now(self):
        for take in ('async()=>false', "async()=>{throw new Error('x')}"):
            out = self.run_it(f'HOST={{take:{take}}};await press();')
            self.assertEqual(([r['id'] for r in out['sent']], out['said']), (['1' * 32], ['Sent. Case D-1042.']))

    def test_a_client_that_is_silent_afterwards(self):
        out = self.run_it('HOST={take:async()=>true};await press();out.ms=await next();')
        self.assertEqual((out['said'], out['ms']), (['Will be sent.'], 5000))

    def test_never_sent_before_the_erp_said_so_and_tried_again_with_the_same_id(self):
        out = self.run_it("ANSWER=()=>null;await press();out.ms=[];for(let n=0;n<4;n++)out.ms.push(await next());ANSWER=()=>({ok:false,code:'too_many',wait_s:7});await next();ANSWER=()=>({ok:true,case:'D-9'});out.ms.push(await next());")
        self.assertEqual(out['ms'], [60000, 300000, 900000, 3600000, 7000])
        self.assertEqual({r['id'] for r in out['sent']}, {'1' * 32})
        self.assertEqual((set(out['said'][:-1]), out['said'][-1], out['waiting'][-1]), ({'Not sent yet. Keep this page open.'}, 'Sent. Case D-9.', 0))
        self.assertEqual(out['sent'][1]['ago_s'], 60)

    def test_one_the_erp_will_never_take(self):
        out = self.run_it("ANSWER=()=>({ok:false,code:'bad_request'});await press();")
        self.assertEqual((out['said'], out['waiting']), (['Not sent. Tell your administrator.'], [0]))

    def test_an_answer_without_a_case_is_not_sent(self):
        self.assertEqual(self.run_it('ANSWER=()=>({ok:true});await press();')['said'], ['Not sent yet. Keep this page open.'])

    def test_one_that_a_client_kept_before_this_page_was_loaded(self):
        out = self.run_it("const a='a'.repeat(32),b='b'.repeat(32);it.state(a,'waiting');it.state(b,'waiting');out.left=it.left();it.state(a,'sent','W-7');it.state(a,'sent','W-7');it.state(b,'failed');")
        self.assertEqual((out['waiting'], out['left'], out['late']), ([1, 2, 1, 0], {'all': 2, 'here': 0}, ['Report sent. Case W-7.', 'Report not sent. Tell your administrator.']))

    def test_the_end_is_told_elsewhere_only_when_its_button_is_away(self):
        for seen, late in (('true', []), ('false', ['Report sent. Case W-7.'])):
            out = self.run_it("HOST={take:async()=>true};await press();SEEN=%s;it.state('1'.repeat(32),'waiting');it.state('1'.repeat(32),'sent','W-7');" % seen)
            self.assertEqual(out['late'], late)

    def test_one_that_only_this_page_has_is_counted_apart(self):
        out = self.run_it("ANSWER=()=>null;await press();it.state('a'.repeat(32),'waiting');out.left=it.left();")
        self.assertEqual(out['left'], {'all': 2, 'here': 1})


STOPPED = """
const out={},LATER=[];let NAMED={},OTHERS=0,SURE=true,QUICK=true,CHANGED=0,ASKED=0;
const it=deskStopped({later:(f,ms)=>LATER.push([ms,f]),sure:()=>SURE,quick:async()=>{ASKED++;return QUICK;},changed:()=>{CHANGED++;},named:n=>NAMED[n]||(['a','b'].includes(n)?[n]:[]),others:()=>OTHERS});
const next=async()=>{const x=LATER.shift();if(!x)return null;await x[1]();return x[0];},MAIL='https://mail.example.com',FILES='https://drive.example.com';
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Stopped(unittest.TestCase):
    """Which page inside the Desk did not open, and how sure that is."""
    def run_it(self, scenario):
        done = subprocess.run(['node', '-e', MODEL + STOPPED + '(async()=>{' + scenario + 'console.log(JSON.stringify(out));})();'], capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:2000])
        return json.loads(done.stdout)

    def test_a_page_that_has_loaded_and_says_nothing(self):
        out = self.run_it("it.watch('m',{origin:MAIL,talks:true});it.loaded('m');out.before=it.state('m');out.ms=await next();out.after=it.state('m');it.heard('m');out.spoke=it.state('m');")
        self.assertEqual(out, {'before': None, 'ms': 20000, 'after': {'code': 'NO_ANSWER', 'certain': False}, 'spoke': None})

    def test_a_page_that_still_loads_is_never_called_silent(self):
        out = self.run_it("it.watch('m',{origin:MAIL,talks:true});out.timers=LATER.length;out.state=it.state('m');")
        self.assertEqual(out, {'timers': 0, 'state': None})

    def test_a_slow_line_is_not_a_fault_of_the_page(self):
        out = self.run_it("QUICK=false;it.watch('m',{origin:MAIL,talks:true});it.loaded('m');await next();await next();out.slow=it.state('m');out.again=LATER.length;QUICK=true;await next();out.quick=it.state('m');")
        self.assertEqual((out['slow'], out['again'], out['quick']['code']), (None, 1, 'NO_ANSWER'))

    def test_silent_for_another_reason(self):
        for why, scenario in {
                'the sign-in was not confirmed': "SURE=false;it.watch('m',{origin:MAIL,talks:true});it.loaded('m');",
                'it never says that it is there': "it.watch('m',{origin:MAIL,talks:false});it.loaded('m');",
                'it spoke before it had loaded': "it.watch('m',{origin:MAIL,talks:true});it.heard('m');it.loaded('m');",
                'it was closed': "it.watch('m',{origin:MAIL,talks:true});it.loaded('m');it.gone('m');"}.items():
            self.assertIsNone(self.run_it(scenario + "while(LATER.length)await next();out.state=it.state('m');")['state'], why)

    def test_it_speaks_while_the_erp_is_asked(self):
        out = self.run_it("const two=deskStopped({later:(f,ms)=>LATER.push([ms,f]),sure:()=>true,quick:async()=>{two.heard('m');return true;},changed(){}});two.watch('m',{origin:MAIL,talks:true});two.loaded('m');await next();out.state=two.state('m');")
        self.assertIsNone(out['state'])

    def test_our_own_page_says_its_status(self):
        out = self.run_it("it.watch('e',{origin:'https://erp.example.com',talks:false});out.all=[200,404,500,502,200].map(s=>{it.loaded('e',s);return it.state('e');});")
        bad = {'code': 'SERVER_ERROR', 'certain': True}
        self.assertEqual(out['all'], [None, None, bad, bad, None])

    def test_a_clients_word_counts_only_for_a_page_of_the_desk_and_once(self):
        out = self.run_it("""it.watch('m',{origin:MAIL,talks:true});const c=CHANGED;
          for(const d of [null,{},{origin:'https://other.example.com',code:'NO_ANSWER'},{origin:MAIL,code:'X'},{origin:MAIL+'/',code:'NO_ANSWER'}])it.failed(d);out.ignored=[it.state('m'),CHANGED-c];
          it.failed({origin:MAIL,code:'SERVER_ERROR'});it.failed({origin:MAIL,code:'NO_ANSWER'});it.failed({origin:MAIL,code:'SERVER_ERROR'});out.state=it.state('m');out.changes=CHANGED-c;""")
        self.assertEqual(out, {'ignored': [None, 0], 'state': {'code': 'SERVER_ERROR', 'certain': True}, 'changes': 1})

    def test_of_several_pages_there_the_one_that_has_not_spoken(self):
        out = self.run_it("it.watch('a',{origin:FILES,talks:true});it.watch('b',{origin:FILES,talks:true});it.heard('a');it.failed({origin:FILES,code:'NO_ANSWER'});out.states=[it.state('a'),!!it.state('b')];")
        self.assertEqual(out['states'], [None, True])

    def test_a_page_that_works_is_never_covered_by_a_word_about_another(self):
        for why, scenario in {
                'it has spoken': "it.watch('a',{origin:FILES,talks:true});it.heard('a');",
                'it has opened': "it.watch('a',{origin:FILES,talks:false});it.loaded('a',200);",
                'two have not opened': "it.watch('a',{origin:FILES,talks:true});it.watch('b',{origin:FILES,talks:true});",
                'a page of Admin is there': "it.watch('a',{origin:FILES,talks:false});OTHERS=1;"}.items():
            self.assertIsNone(self.run_it(scenario + "it.failed({origin:FILES,code:'SERVER_ERROR'});out.state=it.state('a');")['state'], why)
        # the client says which: that one and no other, and nothing for one that the Desk does not watch
        out = self.run_it("it.watch('a',{origin:FILES,talks:false});it.loaded('a',200);it.watch('b',{origin:FILES,talks:true});it.failed({origin:FILES,code:'NO_ANSWER',frame:'admin'});out.none=[it.state('a'),it.state('b')];"
                          "it.failed({origin:MAIL,code:'NO_ANSWER',frame:'b'});out.other=it.state('b');it.failed({origin:FILES,code:'NO_ANSWER',frame:'b'});out.one=[it.state('a'),!!it.state('b')];")
        self.assertEqual(out, {'none': [None, None], 'other': None, 'one': [None, True]})

    def test_a_name_that_two_frames_have_never_covers_the_one_that_works(self):
        out = self.run_it("NAMED={drive:['a','b']};const word=()=>it.failed({origin:FILES,code:'SERVER_ERROR',frame:'drive'});it.watch('a',{origin:FILES,talks:true});it.heard('a');it.watch('b',{origin:FILES,talks:true});"
                          "word();out.failed=[it.state('a'),!!it.state('b')];it.heard('b');word();out.both=[it.state('a'),it.state('b')];")
        self.assertEqual(out, {'failed': [None, True], 'both': [None, None]})

    def test_the_page_of_erpnext_never_names_a_record(self):
        out = self.run_it("out.pages=[['Form','Sales Invoice','SINV-1'],['List','Employee','List'],['query-report','Face Check Results'],['field-attendance'],['print','Salary Slip','X 1'],['First Person'],[],null].map(erpPage);")
        self.assertEqual(out['pages'], ['erp.sales_invoice', 'erp.employee', 'report.face_check_results', 'page.field_attendance', 'erp.salary_slip', 'desk.erpnext', 'desk.erpnext', 'desk.erpnext'])
        from erpnext_drive_integrations.error_reports import rules
        for page in out['pages']:
            self.assertTrue(rules.PAGE.fullmatch(page), page)


FIELD = (ROOT / 'erpnext_drive_integrations/public/custom_hr/field.js').read_text(encoding='utf-8')
FAULT = FIELD[FIELD.index('/* FAULT-MODEL-BEGIN */'):FIELD.index('/* FAULT-MODEL-END */')] + """
const out={toasts:[],gone:0,said:[],sent:[],removed:0},LATER=[];let OFFER=true,ANSWER=()=>({ok:true,case:'D-7'}),PRESS=null,N=0,T=0;
const it=faultReport({toast:m=>{out.toasts.push(m);return{remove(){out.gone++;}};},now:()=>T,later:(f,ms)=>LATER.push([ms,f]),id:()=>String(++N).repeat(32),offer:async()=>OFFER,open:async r=>{out.sent.push(r);return ANSWER(r);},
  box:(a,b,press)=>{out.said.push(a,b);PRESS=press;return{say:t=>out.said.push(t),remove:()=>{out.removed++;}};}});
const fault=Object.assign(Error('Could not complete this action.'),{fault:true}),settle=()=>new Promise(r=>setTimeout(r,5));
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class FieldAttendance(unittest.TestCase):
    def run_it(self, scenario):
        done = subprocess.run(['node', '-e', FAULT + '(async()=>{' + scenario + 'console.log(JSON.stringify(out));})();'], capture_output=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:2000])
        return json.loads(done.stdout)

    def test_a_server_error_has_the_button_and_one_press_is_one_report(self):
        out = self.run_it("await it.failed(fault);PRESS();PRESS();await settle();it.over();")
        self.assertEqual(out['said'], ["Didn't work.", "Sends this message and the page's name.", 'Sent. Case D-7.'])
        self.assertEqual((len(out['toasts']), out['gone'], len(out['sent']), out['removed']), (1, 1, 1, 1))
        from erpnext_drive_integrations.error_reports import rules
        self.assertEqual(rules.check(out['sent'][0])['page'], 'www.field_team')

    def test_a_refusal_and_a_site_without_reports_keep_the_old_message(self):
        out = self.run_it("await it.failed(Error('Under 18'));OFFER=false;await it.failed(fault);")
        self.assertEqual((out['toasts'], out['gone'], out['said']), (['Under 18', 'Could not complete this action.'], 0, []))

    def test_it_is_said_at_once_and_stays_while_the_erp_says_nothing_about_reports(self):
        out = self.run_it("OFFER=new Promise(()=>{});const over=it.failed(fault);out.atonce=out.toasts.length;const[ms,f]=LATER.shift();f();await over;out.ms=ms;")
        self.assertEqual((out['atonce'], out['ms'], out['gone'], out['said']), (1, 3000, 0, []))

    def test_without_an_answer_it_is_sent_later_with_the_same_id(self):
        out = self.run_it("ANSWER=()=>null;await it.failed(fault);PRESS();await settle();it.over();out.kept=out.removed;LATER.shift();const[ms,f]=LATER.shift();T=ms;ANSWER=()=>({ok:true,case:'D-7'});f();await settle();out.ms=ms;")
        self.assertEqual((out['said'][2:], out['kept'], out['ms']), (['Not sent yet. Keep this page open.', 'Sent. Case D-7.'], 0, 60000))
        self.assertEqual((len({r['id'] for r in out['sent']}), out['sent'][1]['ago_s']), (1, 60))

    def test_only_500_and_above_is_a_fault(self):
        self.assertIn('{fault:response.status>=500}', FIELD)
        self.assertEqual(FIELD.count('void FAULT.failed(e)'), 3)


# Of Frappe 16 what the Desk touches: its box for a server error (frappe/public/js/frappe/request.js), and the box for a refusal beside it.
FRAPPE = """<!doctype html><title>x</title><div id="box" hidden><h4 class="modal-title"></h4><div id="body"></div><button id="go"></button></div><script>
const at=s=>[document.querySelector(s)],go=at('#go')[0],COPIED=[];
window.__=x=>x;window.frappe={get_route:()=>['Form','Sales Invoice','SINV-1'],request:{ajax_count:0,report_error(xhr){const exc=JSON.parse(xhr.responseText).exc;if(!exc)return;
 const d=frappe.error_dialog=frappe.error_dialog||{$wrapper:at('#box'),$body:at('#body'),get_primary_btn:()=>[go],set_title(t){at('.modal-title')[0].textContent=t;},set_primary_action(t,f){go.textContent=t;go.onclick=()=>f();}};
 if(!frappe.titled){frappe.titled=true;d.set_title('Server Error');}d.set_primary_action('Copy error to clipboard',()=>COPIED.push(1));d.$body[0].textContent=exc;at('#box')[0].hidden=false;}}};
parent.postMessage({source:'cloud-session',type:'ready'},'*');window.fails=exc=>frappe.request.report_error({responseText:JSON.stringify(exc?{exc}:{})},{});</script>"""
SILENT = '<!doctype html><title>x</title>nothing is said here'
# The tests' clock takes the browser's own record of a page's answer away, so this page brings its status along.
BAD_GATEWAY = '<h1>502</h1><script>performance.getEntriesByType=()=>[{responseStatus:502}]</script>'


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InTheDesk(shared.Browser):
    """The whole Desk page with its frames; the ERP and the applications are stand-ins."""
    LINE = "Sends this message and the page's name."

    def setUp(self):
        super().setUp()
        self.answers('error_reports.api.offer', {'ok': True, 'on': True, 'sms': False})
        self.answers('error_reports.api.open', {'ok': True, 'case': 'D-1042'})

    def go(self, page, app, ms=3000):
        page.evaluate("s=>document.querySelector(s).click()", '[data-status="%s"]' % app if app in ('mail', 'chat') else '[data-app-id="%s"]' % app)
        self.run_on(page, ms)

    def stands(self, page):
        """What the panel says and offers, and whether it is the bar; None when it is away."""
        return page.evaluate("""()=>{const p=[...document.querySelectorAll('#ph-frames>.ph-tab-fail')].find(x=>!x.hidden&&x.offsetParent);
          return p&&[p.querySelector('p').textContent,[...p.querySelectorAll('button')].filter(b=>!b.hidden).map(b=>b.textContent),p.classList.contains('ph-tab-low')];}""")

    def reported(self):
        return [json.loads(b['report']) for b in self.called('open')]

    def silent(self):
        """The applications say nothing, as an error page does, until this is stopped."""
        stands_in = mock.patch.object(wc, 'APP_PAGE', SILENT)
        stands_in.start()
        self.addCleanup(mock.patch.stopall)
        return stands_in

    def test_a_client_says_that_mail_did_not_open(self):
        speaks = self.silent()
        page = self.client()
        self.go(page, 'mail')
        page.evaluate("ON.frame({origin:'https://other.example.net',code:'NO_ANSWER'})")
        self.run_on(page, 1000)
        self.assertIsNone(self.stands(page), 'an origin the Desk never put there')
        page.evaluate("ON.frame({origin:'https://mail.example.com',code:'SERVER_ERROR'});ON.frame({origin:'https://mail.example.com',code:'NO_ANSWER'})")
        self.run_on(page, 1000)
        self.assertEqual(self.stands(page), ["Mail didn't open.", ['Try again', 'Report error'], False])
        page.click('#ph-frames >> text="Report error"')
        self.run_on(page, 1000)
        self.assertIn('Sent. Case D-1042.', page.inner_text('#ph-frames .ph-report-say'))
        self.assertEqual([(r['page'], r['code'], r['message']) for r in self.reported()], [('desk.mail', 'SERVER_ERROR', "Mail didn't open.")])
        self.go(page, 'erpnext')
        self.assertIsNone(self.stands(page), 'another page is in front')
        self.go(page, 'mail')
        self.assertIsNotNone(self.stands(page))
        speaks.stop()
        page.click('#ph-frames >> text="Try again"')
        self.run_on(page, 2000)
        self.assertIsNone(self.stands(page), 'loaded anew, and it spoke')

    def test_reports_not_taken_still_say_what_happened(self):
        self.answers('error_reports.api.offer', {'ok': True, 'on': False, 'sms': False})
        self.silent()
        page = self.client()
        self.go(page, 'mail')
        page.evaluate("ON.frame({origin:'https://mail.example.com',code:'NO_ANSWER'})")
        self.run_on(page, 1000)
        self.assertEqual(self.stands(page), ["Mail didn't open.", ['Try again'], False])

    def test_no_connection_is_not_a_fault(self):
        self.silent()
        self.answers('error_reports.api.offer', 'nothing of this form')
        page = self.client()
        self.go(page, 'mail')
        page.evaluate("ON.frame({origin:'https://mail.example.com',code:'NO_ANSWER'})")
        self.run_on(page, 2000)
        self.assertIsNone(self.stands(page))
        self.answers('error_reports.api.offer', {'ok': True, 'on': True})
        self.run_on(page, 20000)
        self.assertIsNotNone(self.stands(page), 'the ERP is back, the page is not')

    ADMIN = {'id': 'admin', 'name': 'Admin', 'url': '/admin-board', 'logo': 'x', 'tabs': [{'id': 'admin', 'name': 'Admin', 'url': '/admin-board'}, {'id': 'alerts', 'name': 'Alerts', 'url': '/admin-alerts'}]}

    def test_a_broken_page_of_admin_never_covers_an_open_erpnext(self):
        page = self.client(own='<!doctype html><title>x</title><input id="typed">', apps=[*wc.APPS, self.ADMIN])
        page.route('**/admin-board*', lambda route: route.fulfill(status=502, content_type='text/html', body=BAD_GATEWAY))
        self.go(page, 'erpnext')
        erp = lambda: next(f for f in page.frames if '/desk/' in f.url)
        erp().fill('#typed', 'not saved yet')
        self.go(page, 'admin')
        for word in ({}, {'frame': 'place-holder-admin-admin'}):
            page.evaluate("w=>ON.frame(Object.assign({origin:'https://erp.example.com',code:'SERVER_ERROR'},w))", word)
            self.run_on(page, 1000)
            self.assertEqual(self.stands(page)[0], 'This page did not open. Nothing was changed.')
            self.go(page, 'erpnext')
            self.assertIsNone(self.stands(page), word)
            self.assertEqual(erp().input_value('#typed'), 'not saved yet')
            self.go(page, 'admin')
        # ERPNext itself
        page.evaluate("ON.frame({origin:'https://erp.example.com',code:'NO_ANSWER',frame:'place-holder-erpnext'})")
        self.go(page, 'erpnext')
        self.assertEqual(self.stands(page), ["ERP didn't open.", ['Try again', 'Report error'], False])

    def test_a_file_open_in_drives_page_is_not_covered_when_the_next_page_of_drive_fails(self):
        page = self.client()
        self.go(page, 'drive')
        file = next(f for f in page.frames if 'drive.example.com' in f.url)
        file.evaluate("tell({type:'file',open:true,path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1',at:'',saving:false})")
        self.run_on(page, 1000)
        file.fill('#f', 'not saved yet')
        page.route('https://drive.example.com/**', lambda route: route.fulfill(status=502, content_type='text/html', body=SILENT))
        tabs = page.locator('#ph-filetabs [role=tab]')
        tabs.first.click()
        self.run_on(page, 2000)
        names = page.evaluate("[...document.querySelectorAll('#ph-frames>iframe')].map(f=>f.name)")
        self.assertEqual(len(names), len(set(names)), names)
        new = next(f.name for f in page.frames if 'drive.example.com' in f.url and f != file)
        page.evaluate("n=>ON.frame({origin:'https://drive.example.com',code:'SERVER_ERROR',frame:n})", new)
        self.run_on(page, 1000)
        self.assertEqual(self.stands(page)[0], "Drive didn't open.", 'the page that failed')
        tabs.last.click()
        self.run_on(page, 1000)
        self.assertIsNone(self.stands(page), 'the file works')
        self.assertEqual(file.input_value('#f'), 'not saved yet')

    def test_the_bar_lies_below_the_message_field_and_can_be_closed(self):
        with mock.patch.object(wc, 'APP_PAGE', SILENT + '<input id="message" style="position:fixed;bottom:0;left:0;right:0;height:40px">'):
            page = self.base(client=False)
            self.go(page, 'chat', 25000)
            places = lambda: page.evaluate('''()=>{const f=document.querySelector('[name=place-holder-chat]').getBoundingClientRect(),b=[...document.querySelectorAll('#ph-frames>.ph-tab-low')].find(x=>!x.hidden),r=b&&b.getBoundingClientRect(),all=document.getElementById('ph-frames').getBoundingClientRect();
              return{page:[f.top-all.top,f.bottom],bar:r&&[r.top,r.bottom],all:all.bottom,seen:b&&b.contains(document.elementFromPoint(r.left+r.width/2,r.top+3))};}''')
            with_bar = places()
            self.assertEqual(self.stands(page), ["Chat didn't open.", ['Try again', 'Report error', '×'], True])
            self.assertGreater(with_bar['bar'][1] - with_bar['bar'][0], 20)
            self.assertEqual((with_bar['page'][0], with_bar['bar'][1], with_bar['seen']), (0, with_bar['all'], True))
            self.assertLessEqual(with_bar['page'][1], with_bar['bar'][0] + 0.5)
            chat = next(f for f in page.frames if 'chat.example.com' in f.url)
            chat.fill('#message', 'hello')
            box = chat.locator('#message').bounding_box()
            self.assertLessEqual(box['y'] + box['height'], with_bar['bar'][0] + 0.5)
            page.click('#ph-frames >> text="×"')
            self.run_on(page, 1000)
            self.assertEqual((self.stands(page), places()['page'][1]), (None, with_bar['all']))
            self.go(page, 'mail')
            self.go(page, 'chat', 30000)
            self.assertIsNone(self.stands(page), 'closed for this page')
            self.assertEqual(chat.input_value('#message'), 'hello')

    def signs_out(self, page):
        """What the question says; the person stays."""
        page.evaluate("document.getElementById('ph-signout').click()")
        self.run_on(page, 3000)
        said = page.inner_text('#ph-leave-title') + ': ' + page.inner_text('#ph-leave-text')
        page.click('#ph-leave button[value=stay]')
        return said

    def test_a_report_kept_by_the_client_is_told_after_the_desk_loads_and_before_a_sign_out(self):
        page = self.client()
        page.evaluate("ON.report({id:'a'.repeat(32),state:'waiting',case:''})")
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), '1 report not sent yet.')
        self.assertEqual(self.signs_out(page), 'Not sent yet: 1 report not sent yet. It goes when you sign in here again.')
        page.evaluate("window.MAY=null;__cloudMayReload().then(x=>{MAY=x;});0")
        self.run_on(page, 3000)
        self.assertIs(page.evaluate('MAY'), True, 'the client keeps it, so a reload loses nothing')
        page.evaluate("ON.report({id:'a'.repeat(32),state:'sent',case:'W-7'})")
        self.run_on(page, 1000)
        self.assertEqual(self.notice(page), 'Report sent. Case W-7.')
        page.evaluate("document.getElementById('ph-signout').click()")
        self.run_on(page, 3000)
        self.assertTrue(self.out, 'nothing waits, so the sign-out asks nothing')

    def test_in_a_browser_it_says_to_keep_the_page_open(self):
        self.answers('error_reports.api.open', 'nothing of this form')
        with mock.patch.object(wc, 'APP_PAGE', SILENT):
            page = self.base(client=False)
            self.go(page, 'mail', 25000)
            page.click('#ph-frames >> text="Report error"')
            self.run_on(page, 1000)
            self.assertEqual(page.inner_text('#ph-frames .ph-report-say >> visible=true'), 'Not sent yet. Keep this page open.')
            self.assertEqual(self.notice(page), '1 report not sent yet.')
            self.assertEqual(self.signs_out(page), 'Not sent yet: 1 report not sent yet. If you sign out now, it will be lost.')
            page.evaluate("window.MAY=null;__cloudMayReload().then(x=>{MAY=x;});0")
            self.run_on(page, 3000)
            self.assertEqual((page.evaluate('MAY'), page.evaluate("document.getElementById('ph-leave').open")), (False, True), "the bar's Reload would lose it too")
            page.click('#ph-leave button[value=stay]')
            self.assertEqual(page.evaluate("Object.keys(localStorage).concat(Object.keys(sessionStorage)).filter(k=>/report/i.test(k))"), [], 'nothing is stored')

    def test_in_a_browser_a_silent_page_gets_a_bar(self):
        with mock.patch.object(wc, 'APP_PAGE', SILENT):
            page = self.base(client=False)
            self.go(page, 'mail', 25000)
            self.assertEqual(self.stands(page), ["Mail didn't open.", ['Try again', 'Report error', '×'], True])
            self.go(page, 'erpnext')
            self.assertIsNone(self.stands(page), 'the person left it')
            self.go(page, 'mail')
            self.assertIsNotNone(self.stands(page))
            page.evaluate("dispatchEvent(new MessageEvent('message',{data:{source:'cloud-session',type:'ready',signedIn:true},origin:'https://mail.example.com',source:document.querySelector('[name=place-holder-mail]').contentWindow}))")
            self.run_on(page, 1000)
            self.assertIsNone(self.stands(page), 'it spoke after all')

    def test_in_a_browser_on_a_slow_line_nothing_is_said(self):
        with mock.patch.object(wc, 'APP_PAGE', SILENT):
            # the ERP answers too, but takes its time
            page = self.base(client=False, first='{let t=0;performance.now=()=>t+=5000;}')
            self.go(page, 'mail', 50000)
            self.assertIsNone(self.stands(page))

    def test_erpnext_answers_with_a_server_error(self):
        page = self.base(client=False, own=FRAPPE)
        page.route('**/desk/**', lambda route: route.fulfill(status=502, content_type='text/html', body=BAD_GATEWAY))
        self.go(page, 'erpnext')
        page.evaluate("()=>{const f=document.querySelector('[name=place-holder-erpnext]'),p=f.parentNode;f.remove();p.append(f);}")
        self.run_on(page, 2000)
        self.assertEqual(self.stands(page), ["ERP didn't open.", ['Try again', 'Report error'], False])

    def box(self, page):
        frame = next(f for f in page.frames if '/desk/' in f.url)
        return frame, lambda: [frame.inner_text('.modal-title'), frame.inner_text('#body'), frame.inner_text('#go')]

    def test_frappes_box_says_and_reports(self):
        page = self.base(client=False, own=FRAPPE)
        self.go(page, 'erpnext')
        frame, says = self.box(page)
        frame.evaluate("fails('SecretError: First Person')")
        self.run_on(page, 1000)
        self.assertEqual(says(), ["Didn't work.", self.LINE, 'Report error'])
        frame.click('#go')
        frame.evaluate("document.getElementById('go').click()")
        self.run_on(page, 1000)
        self.assertEqual(says()[1], 'Sent. Case D-1042.')
        self.assertEqual([(r['page'], r['kind'], r['message']) for r in self.reported()], [('erp.sales_invoice', 'other', "Didn't work.")])
        frame.evaluate("fails('Another')")
        self.run_on(page, 1000)
        self.assertEqual((says(), frame.is_enabled('#go')), (["Didn't work.", self.LINE, 'Report error'], True))

    def test_frappes_box_stays_its_own_while_no_reports_are_taken(self):
        self.answers('error_reports.api.offer', {'ok': True, 'on': False})
        page = self.base(client=False, own=FRAPPE)
        self.go(page, 'erpnext')
        frame, says = self.box(page)
        frame.evaluate("fails('ValueError: x')")
        self.run_on(page, 1000)
        self.assertEqual(says(), ['Server Error', 'ValueError: x', 'Copy error to clipboard'])
        frame.click('#go')
        self.assertEqual(frame.evaluate('COPIED.length'), 1)

    def test_switched_off_afterwards_the_box_is_frappes_again(self):
        page = self.base(client=False, own=FRAPPE)
        self.go(page, 'erpnext')
        frame, says = self.box(page)
        frame.evaluate("fails('One')")
        self.run_on(page, 1000)
        frame.click('#go')
        self.answers('error_reports.api.offer', {'ok': True, 'on': False})
        self.run_on(page, 61000)
        frame.evaluate("fails('ValueError: x')")
        self.run_on(page, 1000)
        self.assertEqual((says(), frame.is_enabled('#go')), (['Server Error', 'ValueError: x', 'Copy error to clipboard'], True))


class Pages(unittest.TestCase):
    def test_every_page_in_such_a_tab_is_private(self):
        text = (ROOT / 'erpnext_drive_integrations/admin_board/desk.py').read_text(encoding='utf-8')
        pages = {'www.' + u.replace('-', '_') for u in re.findall(r"'url': '/([a-z-]+)'", text)}
        self.assertGreater(len(pages), 5)
        self.assertEqual(pages - set(RULES['pages']['private']), set(), 'the Desk covers everything there: when a page is open, it may say so')

    def test_its_words_may_be_drawn_again(self):
        self.assertLessEqual({'Try again', 'Report error'}, set(RULES['labels']))

    def test_the_button_waits_for_the_erps_offer(self):
        block = PAGE[PAGE.index('/* P107-MODEL-END */'):PAGE.index('if(!ownWindow){const helpErp=')]
        self.assertIn('button.hidden=under.hidden=true;', block)
        # Frappe's box: first its own, then ours only when the ERP takes reports
        self.assertIn('if(!can||!can.on||!d', block)
        self.assertIn("deskErp('error_reports.api.offer')", block)


if __name__ == '__main__':
    unittest.main()
