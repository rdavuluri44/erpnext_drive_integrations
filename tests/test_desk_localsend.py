"""P308: LocalSend on a thin client, the Desk's and Drive's halves (owner, 20 December 2026: "you're building context
menu for sending a file. give a small lookup there for the sender to find recipient with name ... get this in the
current build").

The owner's table:

| Situation | Text | Next |
| Someone sends you a file | "LS_<name> wants to send you <file> (<size>)." | Accept / Decline |
  (changed the same day, "go, both as recommended": the send list's mark beside the sender: a verified colleague's
  full name with a green tick, "Ravi Kumar ✓ wants to send you report.xlsx (2.1 MB).", anyone else "LS_<name>" with a
  yellow question mark)
| Accepted | "Saved to Drive → Downloads: <file>" (changed the same day from "Saved to Drive › Received: <file>": "we already
  have 'Downloads' lets use it rather than creating another folder") | — |
| Drive right-click on a file | "Send to…", then a box "Type a name" listing matching names | pick one |
| No match | "No one found with that name." | — |
| Waiting | "Waiting for LS_<name> to accept…" | Cancel |
| Sent | "Sent to LS_<name>." | — |
| Declined | "LS_<name> declined the file." | — |
| Too large | "This file is larger than <N> MB and can't be sent." | — |
| Failed | "Could not send. Nothing was sent." | try again |

Added the same day: "Send to…" on any file the person can open, of an allowed type (no send-folder limit); received
files are virus-scanned by Drive: "This file had a virus and was not saved.", and "(still being checked for viruses)"
after about 30 seconds.

The Desk's model (between P308-MODEL-BEGIN and -END) and Drive's pure checks run in node; Drive's save with the scan
runs in node with a stand-in fetch; the rest is pinned as text. The local API is the thin client's guide's
(docs/guides/thin-client-localsend.md on branch p308/localsend).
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
MODEL = SCRIPT[SCRIPT.index('/* P308-MODEL-BEGIN */'):SCRIPT.index('/* P308-MODEL-END */')]
GLUE = SCRIPT[SCRIPT.index('/* P308-MODEL-END */'):SCRIPT.index('/* P190: downloads on a thin client.')]
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
PURE = DRIVE[DRIVE.index('/* P308-DRIVE-PURE-BEGIN */'):DRIVE.index('/* P308-DRIVE-PURE-END */')]
_AT = DRIVE.index('/* P308 (owner, 20 December 2026')
DRIVE_BLOCK = DRIVE[_AT:DRIVE.index('\n})();', _AT) + 6]
SAVE = DRIVE[DRIVE.index('async function scanned'):DRIVE.index('/* P219: "Add a file from Drive"')]


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


def model(expr):
    return node(MODEL + '\nconst m=localSendModel();console.log(JSON.stringify(' + expr + '));')


PEERS = [{'to': 'A1@10.0.0.1', 'alias': 'LS_ravi', 'fingerprint': 'A1'},
         {'to': 'B2@10.0.0.2', 'alias': 'Priya Phone', 'fingerprint': 'B2'},
         {'to': 'C3@10.0.0.3', 'alias': 'LS_aravind', 'fingerprint': 'C3'},
         {'to': 'A1@10.0.0.1', 'alias': 'LS_ravi', 'fingerprint': 'A1'},
         {'to': 'D4@10.0.0.4', 'alias': 'LS_rená', 'fingerprint': 'D4'}, {'to': 'E5@10.0.0.5', 'alias': ''},
         {'alias': 'LS_x', 'fingerprint': 'X9'},
         {'to': 'F6@100.64.0.6', 'alias': 'LS_kumar', 'fingerprint': 'F6', 'verified': True, 'full_name': 'Suresh Kumar'},
         {'to': 'G7@10.0.0.7', 'alias': 'LS_fake', 'fingerprint': 'G7', 'verified': False, 'full_name': 'Suresh Kumar'}]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Lookup(unittest.TestCase):
    """The box "Type a name": matching names show at once as the person types."""

    def names(self, typed):
        return [x['name'] for x in model('m.filter(%s,%s)' % (json.dumps(PEERS), json.dumps(typed)))]

    def test_empty_box_lists_everyone_once_a_to_z(self):
        self.assertEqual(self.names(''), ['LS_aravind', 'LS_fake', 'LS_Priya Phone', 'LS_ravi', 'LS_rená', 'Suresh Kumar'])

    def test_any_case_part_of_the_name_and_ls_prefix_not_needed(self):
        self.assertEqual(self.names('RAV'), ['LS_ravi', 'LS_aravind'])  # starts-with first
        self.assertEqual(self.names('ls_rav'), ['LS_ravi', 'LS_aravind'])
        self.assertEqual(self.names('phone pri'), ['LS_Priya Phone'])

    def test_accents_ignored(self):
        self.assertEqual(self.names('rena'), ['LS_rená'])

    def test_no_match_shows_the_agreed_text(self):
        self.assertEqual(self.names('zz'), [])
        view = model("m.sendView({step:'pick',matches:[]})")
        self.assertEqual(view['text'], 'No one found with that name.')
        self.assertTrue(view['find'])

    def test_the_same_device_on_two_addresses_is_two_rows(self):
        two = [{'to': 'A1@10.0.0.1', 'alias': 'LS_ravi'}, {'to': 'A1@100.64.0.1', 'alias': 'LS_ravi', 'verified': True, 'full_name': 'Ravi Rao'}]
        self.assertEqual([x['id'] for x in model("m.filter(%s,'ravi')" % json.dumps(two))], ['A1@10.0.0.1', 'A1@100.64.0.1'])

    def test_the_pick_carries_the_rows_to(self):
        self.assertEqual(model("m.filter(%s,'priya')" % json.dumps(PEERS)),
                         [{'id': 'B2@10.0.0.2', 'name': 'LS_Priya Phone', 'alias': 'LS_Priya Phone', 'verified': False}])

    def test_verified_shows_the_full_name_and_matches_name_and_alias(self):
        want = [{'id': 'F6@100.64.0.6', 'name': 'Suresh Kumar', 'alias': 'LS_kumar', 'verified': True}]
        self.assertEqual(model("m.filter(%s,'suresh')" % json.dumps(PEERS)), want)
        self.assertEqual(model("m.filter(%s,'ls_kum')" % json.dumps(PEERS)), want)

    def test_an_unverified_full_name_is_never_shown_or_searched(self):
        self.assertEqual(self.names('fake'), ['LS_fake'])
        self.assertNotIn('LS_fake', self.names('suresh'))

    def test_a_windows_client_is_shown_without_a_tick_whatever_it_claims(self):
        """P198 (security review, 24 December 2026): the thin client answers verified: false and no name for it."""
        peer = {'to': 'W1@100.64.0.12', 'alias': 'LS_asha \u2713', 'fingerprint': 'W1', 'source': 'private-network',
                'device_model': 'Windows', 'verified': False, 'full_name': 'Asha Rao'}
        self.assertEqual(model("m.filter(%s,'asha')" % json.dumps([peer])),
                         [{'id': 'W1@100.64.0.12', 'name': 'LS_asha', 'alias': 'LS_asha', 'verified': False}])
        offer = {'id': 'o1', 'from': {'alias': 'Asha Rao \u2714\ufe0f'}, 'verified': False, 'full_name': 'Asha Rao',
                 'files': [{'name': 'plan.pdf', 'size': 2048}]}
        got = model("m.inbox().update(%s)" % json.dumps([offer]))
        self.assertEqual((got['name'], got['verified']), ('LS_Asha Rao', False))
        self.assertIn(' wants to send you plan.pdf (2 KB).', got['text'])

    def test_sending_texts_keep_the_ls_name(self):
        got = model("m.sendView(m.pick({size:1},m.filter(%s,'suresh')[0],10)).text" % json.dumps(PEERS))
        self.assertEqual(got, 'Waiting for LS_kumar to accept…')


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Texts(unittest.TestCase):
    """Every text exactly as in the owner's table."""

    def test_incoming_question(self):
        offer = {'id': 'o1', 'from': {'alias': 'LS_ravi'}, 'files': [{'name': 'Budget.xlsx', 'size': 2621440}], 'total': 2621440}
        got = model("(()=>{const i=m.inbox();return i.update([%s]);})()" % json.dumps(offer))
        self.assertEqual(got['text'], 'LS_ravi wants to send you Budget.xlsx (2.5 MB).')

    def test_incoming_question_carries_the_send_lists_mark(self):
        base = {'from': {'alias': 'LS_ravi'}, 'files': [{'name': 'report.xlsx', 'size': 2202010}], 'total': 2202010}
        cases = [dict(base, id='v', verified=True, full_name='Ravi Kumar'),
                 dict(base, id='u', verified=False, full_name='Ravi Kumar'),     # a name without verified is never shown
                 dict(base, id='n', verified=True, full_name=''),                # as the send list: no name, no tick
                 dict(base, id='o')]                                             # an older thin client: no fields
        got = model("%s.map(o=>m.inbox().update([o]))" % json.dumps(cases))
        self.assertEqual([(g['name'], g['verified'], g['rest']) for g in got], [
            ('Ravi Kumar', True, ' wants to send you report.xlsx (2.1 MB).'),
            ('LS_ravi', False, ' wants to send you report.xlsx (2.1 MB).'),
            ('LS_ravi', False, ' wants to send you report.xlsx (2.1 MB).'),
            ('LS_ravi', False, ' wants to send you report.xlsx (2.1 MB).')])
        self.assertEqual(got[0]['text'], 'Ravi Kumar wants to send you report.xlsx (2.1 MB).')

    def test_sending_steps(self):
        out = model("['waiting','sent','declined','failed'].map(s=>m.sendView({step:s,to:'ravi'}))")
        self.assertEqual([v['text'] for v in out], ['Waiting for LS_ravi to accept…', 'Sent to LS_ravi.',
                                                    'LS_ravi declined the file.', 'Could not send. Nothing was sent.'])
        self.assertEqual([(v['cancel'], v['retry']) for v in out], [(True, False), (False, False), (False, False), (True, True)])

    def test_too_large_uses_the_setting(self):
        out = model("[m.pick({size:11*1048576},{id:'A1',alias:'LS_ravi'},10),m.pick({size:10*1048576},{id:'A1',alias:'LS_ravi'},10)]")
        self.assertEqual(out[0]['step'], 'too-large')
        self.assertEqual(out[1]['step'], 'waiting')
        self.assertEqual(model("m.sendView(m.pick({size:11*1048576},{id:'A1',alias:'LS_ravi'},10)).text"),
                         "This file is larger than 10 MB and can't be sent.")

    def test_received_texts_with_the_virus_scan(self):
        out = model("[m.saveText({ok:true,scan:'clean'},'a.pdf'),m.saveText({ok:true,scan:'pending'},'a.pdf'),"
                    "m.saveText({ok:false,reason:'infected'},'a.pdf'),m.saveText({ok:false,reason:'upload-507'},'a.pdf')]")
        self.assertEqual(out, ['Saved to Drive → Downloads: a.pdf',
                               'Saved to Drive → Downloads: a.pdf (still being checked for viruses)',
                               'This file had a virus and was not saved.',
                               'Could not save the file. Nothing was saved.'])

    def test_the_transfer_record_gets_the_drive_copy_or_the_virus(self):
        """P311 (owner, 20 December 2026: "LS: server need to keep a track of who sent whom and what"): "saved" tells
        the service where the receiver's copy is, for the record it reports to the ERP."""
        out = model("[m.savedNote({ok:true,name:'a.pdf',fileId:'s$p!1'},'a (2).pdf','https://drive.example.com'),"
                    "m.savedNote({ok:true,name:'a.pdf'},'a.pdf','https://drive.example.com'),"
                    "m.savedNote({ok:true,fileId:'bad id'},'a.pdf','https://drive.example.com'),"
                    "m.savedNote({ok:false,reason:'infected'},'a.pdf','https://drive.example.com')]")
        self.assertEqual(out, [
            {'result': 'accepted', 'drive_path': 'Personal/Downloads/a (2).pdf',
             'drive_link': 'https://drive.example.com/f/s%24p!1'},
            {'result': 'accepted', 'drive_path': 'Personal/Downloads/a.pdf', 'drive_link': ''},
            {'result': 'accepted', 'drive_path': 'Personal/Downloads/a.pdf', 'drive_link': ''},
            {'result': 'virus'}])

    def test_transfer_states(self):
        out = model("['waiting','accepted','done','declined','failed','cancelled','x'].map(m.sendStep)")
        self.assertEqual(out, ['waiting', 'waiting', 'sent', 'declined', 'failed', 'failed', 'waiting'])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Prompt(unittest.TestCase):
    """Accept / Decline: one question at a time; an offer that went away is no longer asked."""

    def test_one_at_a_time_and_gone_offers_drop(self):
        a = {'id': 'a', 'from': {'alias': 'ravi'}, 'files': [{'name': 'a.pdf', 'size': 10}]}
        b = {'id': 'b', 'from': {'alias': 'LS_priya'}, 'files': [{'name': 'b.png', 'size': 2048}]}
        out = model("(()=>{const i=m.inbox(),r=[];r.push(i.update(%s));r.push(i.update(%s));i.answer('a');r.push(i.update(%s));r.push(i.update([]));r.push(i.update(%s));return r.map(x=>x&&x.text);})()"
                    % (json.dumps([a, b]), json.dumps([a, b]), json.dumps([a, b]), json.dumps([a, b])))
        self.assertEqual(out, ['LS_ravi wants to send you a.pdf (10 B).', 'LS_ravi wants to send you a.pdf (10 B).',
                               'LS_priya wants to send you b.png (2 KB).', None,
                               'LS_priya wants to send you b.png (2 KB).'])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class Settings(unittest.TestCase):
    """The thin client's status: defaults and limits; types as name endings for Drive's menu."""

    def test_defaults(self):
        s = model('m.settings(null)')
        self.assertFalse(s['up'])
        self.assertEqual(s['maxMb'], 10)
        self.assertIn('pdf', s['types'])
        self.assertIn('jpg', s['types'])
        self.assertNotIn('mp3', s['types'])
        self.assertNotIn('svg', s['types'])

    def test_values_from_the_service(self):
        s = model("m.settings({available:true,signed_in:true,send:true,max_mb:25,allowed_types:['audio']})")
        self.assertEqual((s['up'], s['send'], s['maxMb']), (True, True, 25))
        self.assertIn('mp3', s['types'])
        self.assertNotIn('pdf', s['types'])
        self.assertEqual(model("m.settings({available:true,allowed_types:['any']}).types"), ['*'])

    def test_out_of_range_falls_back(self):
        self.assertEqual(model("[0,101,2.5,'x'].map(n=>m.settings({max_mb:n}).maxMb)"), [10, 10, 10, 10])
        self.assertFalse(model("m.settings({available:true,signed_in:false}).up"))
        self.assertFalse(model("m.settings({available:true,send:false}).send"))


@unittest.skipUnless(shutil.which('node'), 'needs node')
class DriveChecks(unittest.TestCase):
    """Drive's half: "Send to…" only on allowed kinds, decided by the name's ending as the thin client does."""

    def check(self, name, ctype, types):
        return node(PURE + '\nconsole.log(JSON.stringify(lsTypeOk(%s,%s,%s)));' % (json.dumps(name), json.dumps(ctype), json.dumps(types)))

    def test_kinds(self):
        self.assertTrue(self.check('Report.PDF', '', ['pdf', 'jpg']))
        self.assertFalse(self.check('tool.exe', 'application/pdf', ['pdf']))
        self.assertFalse(self.check('noext', '', ['pdf']))
        self.assertTrue(self.check('noext', '', ['*']))
        self.assertTrue(self.check('a.png', 'image/png', ['image/*']))

    def test_drive_answers_only_the_desk_and_only_after_on(self):
        self.assertIn("e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk'", DRIVE_BLOCK)
        self.assertIn("if(!on||!target)return;", DRIVE_BLOCK)
        self.assertIn("else if(d.type==='ls-file'&&on)void bytes(d);", DRIVE_BLOCK)
        self.assertIn("'Send to…'", DRIVE_BLOCK)
        self.assertIn("Authorization:'Bearer '+t", DRIVE_BLOCK)
        self.assertIn(',DESK,moved||[])', DRIVE_BLOCK)


SAVE_PROBE = r"""
const calls=[];let ANSWERS=__ANSWERS__;const setTimeout=f=>Promise.resolve().then(f);
const fetch=async(url,o)=>{calls.push([o.method||'GET',url]);const st=(ANSWERS[o.method||'GET']||[]).shift();return{status:st,ok:st>=200&&st<300,json:async()=>({id:'s$p'})};};
const token=()=>'t',ASKED={},out=[];const reply=(type,extra)=>out.push(Object.assign({type},extra));
__SAVE__
(async()=>{await saveDownload({id:'q',name:'a.pdf',buffer:new ArrayBuffer(3)},'ls-saved',true);console.log(JSON.stringify({out,calls}));})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class VirusScan(unittest.TestCase):
    """A received file is reported saved only once Drive's scan let it through (425 while processing, 404 deleted)."""

    def run_save(self, heads):
        answers = {'GET': [200], 'MKCOL': [201], 'PUT': [201], 'HEAD': heads}
        return node(SAVE_PROBE.replace('__ANSWERS__', json.dumps(answers)).replace('__SAVE__', SAVE))

    def test_clean(self):
        got = self.run_save([404, 425, 425, 200])
        self.assertEqual(got['out'], [{'type': 'ls-saved', 'id': 'q', 'ok': True, 'name': 'a.pdf', 'scan': 'clean'}])
        self.assertIn(['MKCOL', '/dav/spaces/s%24p/Downloads'], got['calls'])

    def test_clean_with_the_files_id(self):
        """P311: Drive's id for the upload (OC-FileId), for the Desk's link in the transfer record."""
        probe = SAVE_PROBE.replace("json:async()=>({id:'s$p'})}", "json:async()=>({id:'s$p'}),headers:{get:h=>h==='OC-FileId'?'abc!1':null}}")
        answers = {'GET': [200], 'MKCOL': [201], 'PUT': [201], 'HEAD': [404, 200]}
        got = node(probe.replace('__ANSWERS__', json.dumps(answers)).replace('__SAVE__', SAVE))
        self.assertEqual(got['out'], [{'type': 'ls-saved', 'id': 'q', 'ok': True, 'name': 'a.pdf', 'scan': 'clean',
                                       'fileId': 'abc!1'}])

    def test_infected(self):
        got = self.run_save([404, 425, 404])
        self.assertEqual(got['out'][0]['ok'], False)
        self.assertEqual(got['out'][0]['reason'], 'infected')

    def test_still_processing_after_30_seconds(self):
        got = self.run_save([404] + [425] * 15)
        self.assertEqual(got['out'][0]['scan'], 'pending')

    def test_a_name_still_processing_is_taken(self):
        got = self.run_save([425, 404, 200])
        self.assertEqual(got['out'][0]['name'], 'a (2).pdf')


class Pinned(unittest.TestCase):
    """Thin clients only; the thin client's local API exactly; the markup."""

    def test_thin_clients_only(self):   # and the Windows client (P198, tests/test_desk_windows_client.py)
        self.assertIn('if(thinClient||window.desktopClient){const LS=localSendModel()', GLUE)

    def test_local_api_calls(self):
        for call in ["BASE='http://127.0.0.1:8770/localsend'", "json('/status')", "json('/peers')", "post('/peers/refresh')",
                     "'/send?to='+id(to)+'&name='+id(name)", "json('/send/'+id(sid))", "'/send/'+id(sid)+'/cancel'",
                     "'/incoming/'+id(oid)+'/'+(accept?'accept':'decline')", "call('/received/'+id(fid))",
                     "'/received/'+id(fid)+'/saved'", "lsApi.saved(f.id,LS.savedNote(d,name,DRIVE))", "saved:(fid,note)=>call('/received/'+id(fid)+'/saved',{method:'POST',body:JSON.stringify(note||{})", "'/received/'+id(fid)+'/failed'", "body:JSON.stringify({reason})", "BASE+'/end'", "'X-Thinclient-Web-Token'"]:
            self.assertIn(call, GLUE)
        self.assertNotIn('http://', GLUE.replace('http://127.0.0.1:8770', '').replace("'http://www.w3.org/2000/svg'", ''))  # the SVG namespace is a name, never fetched

    def test_markup(self):
        for part in ['<h2 id="ph-ls-title">Send to…</h2>', 'placeholder="Type a name"', '>Cancel</button>',
                     '>Try again</button>', "label:'Decline'", "label:'Accept'"]:
            self.assertIn(part, PAGE)
        style = re.sub(r'/\*.*?\*/', '', PAGE[PAGE.index('<style>'):PAGE.index('</style>')].replace('{% raw %}', '').replace('{% endraw %}', ''), flags=re.S)
        self.assertEqual(style.count('{'), style.count('}'), 'a missing } once kept the marks\' colours for narrow windows only')

    def test_a_failed_save_is_told_after_the_last_try(self):
        self.assertIn('const SAVE_TRIES=3;', MODEL)
        keep = GLUE[GLUE.index('async function keep'):]
        keep = keep[keep.index('const n=(tries.get(f.id)'):]
        self.assertLess(keep.index('if(n<LS.SAVE_TRIES){setTimeout(()=>saving.delete(f.id),60000);return;}'), keep.index('lsApi.failed('))
        self.assertLess(keep.index('lsApi.failed('), keep.index('toast(LS.T.notSaved,true)'))

    def test_marks_with_their_labels(self):
        self.assertIn("label=ok?'verified':'unverified'", GLUE)
        self.assertIn("m.setAttribute('role','img');m.setAttribute('aria-label',label);m.title=label;", GLUE)
        self.assertIn('.ph-ls-ok{color:#2e7d32}', PAGE)
        self.assertIn('.ph-ls-unknown{color:#b7791f}', PAGE)
        self.assertIn('b.append(mark(m.verified),t)', GLUE)
        self.assertIn("name:c.name,mark:()=>mark(c.verified)", GLUE)
        self.assertIn("s.textContent=n.name;box.replaceChildren(s,' ',mark,n.text.slice(n.name.length))", SCRIPT)

    def test_my_full_name_goes_once_and_never_a_mail_address(self):
        self.assertEqual(model("['  Suresh   Kumar ','someone@example.com','',null].map(m.meName)"), ['Suresh Kumar', '', '', ''])
        self.assertIn("me:full_name=>call('/me',{method:'POST',body:JSON.stringify({full_name})", GLUE)
        self.assertIn("const myName=LS.meName(($('ph-user')||{}).title||'')", GLUE)
        self.assertIn("s.full_name===myName||Date.now()-toldName<60000)return;", GLUE)
        self.assertIn("sending=await lsApi.send(peer.id,", GLUE)

    def test_drive_frames_only(self):
        self.assertIn("e.origin===DRIVE&&e.data?.source==='cloud-session'&&driveFrames().some(f=>f.contentWindow===e.source)", GLUE)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_scripts_parse(self):
        for code in (SCRIPT, DRIVE):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'x.js'
                path.write_text(code, encoding='utf-8')
                done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[:400])


if __name__ == '__main__':
    unittest.main()
