"""The Desk's "Report error" (docs/guides/report-error.md; the block P107 of www/place_holder.html): who sends, what the person reads, and that
one press is one report. The script that stands in the page runs in Node.js. Written with AI assistance (Claude)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
MODEL = PAGE[PAGE.index('/* P107-MODEL-BEGIN */'):PAGE.index('/* P107-MODEL-END */')]
RULES = json.loads((ROOT / 'erpnext_drive_integrations/error_reports/grey.json').read_text(encoding='utf-8'))

STAND_IN = """
const out={said:[],sent:[],took:[],waiting:[]},LATER=[];let T=0,ANSWER=()=>({ok:true,case:'D-1042'}),HOST=null,N=0;
const it=deskReporting({host:()=>HOST,open:async r=>{out.sent.push(r);return ANSWER(r);},id:()=>String(++N).repeat(32),now:()=>T,later:(f,ms)=>LATER.push([ms,f]),waiting:n=>out.waiting.push(n)});
const WHAT={page:'www.admin_alerts',code:'SERVER_ERROR',message:'This page did not open. Nothing was changed.'},PLACE={all:true,boxes:[],labels:[],names:['First Person']};
const press=()=>it.press(WHAT,PLACE,t=>out.said.push(t)),settle=()=>new Promise(r=>setTimeout(r,5));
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
        self.assertEqual((set(out['said'][:-1]), out['said'][-1], out['waiting'][-1]), ({'Will be sent.'}, 'Sent. Case D-9.', 0))
        self.assertEqual(out['sent'][1]['ago_s'], 60)

    def test_one_the_erp_will_never_take(self):
        out = self.run_it("ANSWER=()=>({ok:false,code:'bad_request'});await press();")
        self.assertEqual((out['said'], out['waiting']), (['Not sent. Tell your administrator.'], [0]))

    def test_an_answer_without_a_case_is_not_sent(self):
        self.assertEqual(self.run_it('ANSWER=()=>({ok:true});await press();')['said'], ['Will be sent.'])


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
        self.assertIn("deskErp('error_reports.api.offer')", block)


if __name__ == '__main__':
    unittest.main()
