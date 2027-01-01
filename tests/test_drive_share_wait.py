"""Sharing waits for the check (owner, 31 December 2026). The agreed table:

| Situation | What shows | Next |
| File is ready | as today | - |
| Still being checked | "Checking the file… Keep this page open." and then it is shared by itself | just wait |
| Longer than 30 seconds | "Not shared yet. Try again in a minute." | try again |
| Virus check rejects it | Drive's own message, as today | - |

The block of integrations/drive/workspace.js runs in node with a stand-in for Drive's answers and
a clock that jumps; the real Drive and its page are in integrations/drive/share_trial.py (GitHub).
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CHECKING, LATER = 'Checking the file… Keep this page open.', 'Not shared yet. Try again in a minute.'
ROOT = Path(__file__).resolve().parents[1]
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
_AT = DRIVE.index('/* Sharing waits (owner')
BLOCK = DRIVE[_AT:DRIVE.index('\n})();', _AT) + 6]

STAND_IN = r"""
const S=__SCENE__,calls=[],notes=[],shown=[],limits=[];let clock=0,titles=[];
let timers=[],last=0;Date.now=()=>clock;globalThis.setTimeout=(f,ms)=>{if(ms!==60000)timers.push({id:++last,at:clock+ms,f});return last;};globalThis.clearTimeout=id=>{timers=timers.filter(t=>t.id!==id);};
(function turn(){setImmediate(()=>{timers.sort((a,b)=>a.at-b.at||a.id-b.id);const t=timers.shift();if(t){clock=t.at;t.f();}if(!S.over)turn();});})();
AbortSignal.timeout=ms=>{limits.push(ms);return ms;};globalThis.window=globalThis;globalThis.location={origin:'https://drive.example.com',href:'https://drive.example.com/files'};
const box=t=>({style:{},querySelector:()=>t});let boxes=[],watch=null;
globalThis.MutationObserver=class{constructor(f){watch=f;}observe(){}disconnect(){}};
globalThis.document={documentElement:{},createElement:()=>({style:{},setAttribute(){},remove(){notes.push('gone');}}),body:{append:n=>{notes.push(n.textContent);shown.push(clock);}},querySelectorAll:()=>boxes};
const answer=(status,body)=>new Response([204].includes(status)?null:JSON.stringify(body||{}),{status});
globalThis.fetch=async(url,init={})=>{const method=init.method||'GET',path=String(url).replace('https://drive.example.com','');calls.push([method,path,clock]);
 if(method==='HEAD'){if(S.silent||S.slow)await new Promise(r=>setTimeout(r,S.silent?init.signal:S.slow));if(S.silent||(S.lost||[]).includes(clock))throw new Error('no answer');if(clock<S.held)return answer(425);return answer(S.gone?404:200);}
 if(method==='POST'&&path.endsWith('/invite')){return answer(S.gone?404:200);}
 return answer(200);};
"""

PROBE = r"""
(async()=>{const at=S.at||'/graph/v1beta1/drives/sp%24a/items/sp%24a!f/invite';
const one=()=>window.fetch('https://drive.example.com'+at,{method:S.method||'POST',headers:{Authorization:'Bearer t'},body:JSON.stringify({recipients:[{objectId:'arun'}]})});
const got=[];for(let left=S.people||1;left>0;left-=4)got.push(...(await Promise.all(Array.from({length:Math.min(4,left)},one))).map(r=>r.status));
titles=(S.messages||[]).map(textContent=>({textContent}));boxes=titles.map(box);watch?.();
S.over=true;console.log(JSON.stringify({got,calls,notes,shown,limits,clock,titles:titles.map(t=>t.textContent),hidden:boxes.filter(b=>b.style.display).length}));})();
"""


def run(**scene):
    code = STAND_IN.replace('__SCENE__', json.dumps({'held': 0, **scene})) + BLOCK + PROBE
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


def did(out, method):
    return [call for call in out['calls'] if call[0] == method]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class SharingWaits(unittest.TestCase):
    def test_a_ready_file_is_shared_at_once_and_nothing_shows(self):
        out = run()
        self.assertEqual((out['got'], out['notes'], out['clock']), ([200], [], 0))
        self.assertEqual(did(out, 'HEAD'), [['HEAD', '/dav/spaces/sp%24a!f', 0]])

    def test_a_held_file_is_shared_by_itself_when_it_is_ready(self):
        out = run(held=5000)
        self.assertEqual(out['got'], [200])
        self.assertEqual(out['notes'], [CHECKING, 'gone'])
        self.assertEqual([call[2] for call in did(out, 'POST')], [5000], 'asked once, and not before the file is ready')

    def test_after_30_seconds_it_is_not_shared_and_says_so(self):
        out = run(held=99000, messages=['Failed to add share for "Arun"'])
        self.assertEqual(out['got'], [425])
        self.assertEqual(out['clock'], 30000)
        self.assertEqual(did(out, 'POST'), [], 'nothing was sent')
        self.assertEqual(out['titles'], [LATER])

    def test_six_people_in_groups_of_four_wait_once(self):
        # the page sends four at a time (its limit for sharing); the last two follow when the first four have their end
        out = run(held=99000, people=6, messages=['Failed to add share for "Arun"'] * 6)
        self.assertEqual(out['got'], [425] * 6)
        self.assertEqual((out['clock'], len(did(out, 'HEAD')), did(out, 'POST')), (30000, 31, []))
        self.assertEqual(out['notes'], [CHECKING, 'gone'])
        self.assertEqual(out['titles'], [LATER] * 6)

    def test_other_messages_stay_as_they_are_and_none_is_hidden(self):
        others = ['Virus found in "other.txt"', 'Failed to upload "plan.txt"']
        out = run(held=99000, messages=[*others, 'Failed to add share for "Arun"', 'Failed to add share for "Meera"'])
        self.assertEqual(out['titles'], [*others, LATER, 'Failed to add share for "Meera"'], 'one call held back, one message changed')
        self.assertEqual(out['hidden'], 0)

    def test_no_answer_about_the_file_does_not_hold_the_sharing(self):
        out = run(silent=True)
        self.assertEqual((out['got'], out['limits'], out['clock']), ([200], [10000], 10000))
        self.assertEqual(out['notes'], [CHECKING, 'gone'])
        self.assertEqual(run(slow=10500)['shown'], [1000], 'after a second, not after ten')

    def test_an_answer_within_a_second_shows_nothing(self):
        self.assertEqual(run(slow=900)['notes'], [])

    def test_an_answer_lost_while_waiting_does_not_end_the_wait(self):
        out = run(held=5000, lost=[2000, 3000])
        self.assertEqual([call[2] for call in did(out, 'POST')], [5000])
        out = run(held=99000, lost=[30000])
        self.assertEqual((out['got'], did(out, 'POST')), ([425], []))

    def test_an_address_that_cannot_be_read_passes(self):
        out = run(at='/graph/v1beta1/drives/sp/items/%E0%A4%A/invite')
        self.assertEqual([call[0] for call in out['calls']], ['POST'])

    def test_a_file_the_virus_check_took_away_gets_drives_own_answer(self):
        out = run(held=3000, gone=True)
        self.assertEqual(out['got'], [404])

    def test_other_calls_are_left_alone(self):
        for scene in ({'at': '/graph/v1beta1/drives/sp%24a/root/invite'}, {'at': '/graph/v1beta1/drives/sp%24a/items/sp%24a!f/createLink'},
                      {'method': 'GET'}):
            with self.subTest(**scene):
                self.assertEqual(len(run(held=99000, **scene)['calls']), 1)


class Pinned(unittest.TestCase):
    def test_only_the_agreed_texts(self):
        self.assertIn(f"CHECKING='{CHECKING}',LATER='{LATER}'", BLOCK)
        self.assertIn('LIMIT=30000', BLOCK)

    def test_the_script_has_a_new_name(self):
        self.assertIn('workspace-20261231-erp.js', (ROOT / 'integrations/drive/config/web-with-picker.json').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
