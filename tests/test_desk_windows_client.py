"""P198, step 1: the Desk in the Windows client (owner, 24 December 2026: "i want experience to be simiar on both
platforms"). The Desk knows it only by `window.desktopClient` (integrations/desktop-client/CONTRACT.md, section 3).

| Situation | What the Desk does |
| Tabs and keys | the tab row, the applications' strip and the keys as on a thin client (tests/test_desk_keys.py); no "Open in its own window" |
| Left out | calculator, clock, calendar, volume, the "Thin client v1.N" line; no call to a thin client's helper |
| LocalSend | the thin client's screens over `helper()`; a received file goes into Drive, as on the thin client (tests/test_desk_notices.py) |
| Put away | the counts go on once a minute; `notify(kind, count)`, never a name or an amount; `open` shows the place |
| Who sends or receives | the green tick and the full name only when the ERP says so for that address; else "unverified" |
| An offer, or the end of the sign-in, while put away | `notify('file', n)`, `notify('signin', 1)` |
| The approval | the helper signs the ERP's challenge; nothing shows |
| Unsaved work, sign-out | `unsaved(names)` when it changes; `signedOut()` on every way out |
| Without a connection | `keepOffline(inbox, tasks)`: the lines the server allows, without pay and amounts |
| Update | "An update is ready. Restart to finish it.", "Restart now", "Later" |

`OnTheServer` and `InNode` run everywhere; `InABrowser` runs the whole page in a headless Chrome with a stand-in for the
program (needs Playwright for Python and Chrome). Written with AI assistance.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.team_tasks import offline_copy  # noqa: E402

PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
BLOCK = SCRIPT[SCRIPT.index('/* P198-WC-BEGIN */'):SCRIPT.index('/* P198-WC-END */')]
SESSION = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
INBOX = (ROOT / 'erpnext_drive_integrations/public/team_tasks/inbox.js').read_text(encoding='utf-8')
CHROME = next((p for p in (r'C:\Program Files\Google\Chrome\Application\chrome.exe', '/usr/bin/google-chrome',
                           shutil.which('google-chrome') or '', shutil.which('chromium') or '') if p and Path(p).exists()), None)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


RIGHTS_PROBE = r"""
const handlers={},calls=[],asked=[],said=[],seen=[],listeners=[];let boxes=[],web=false,answers={};
const appShown=[],wcJson={},document={body:{},querySelectorAll:()=>boxes},webForSwitch={front:()=>web};
class MutationObserver{constructor(f){listeners.push(f);}observe(){}}
const $=()=>({textContent:'{"csrf":"t"}'}),sayIt=t=>said.push(t),fromHash=()=>({id:'admin'});
const window={desktopClient:{can:CAN,rights:{on:(n,f)=>{handlers[n]=f;},open:async id=>{calls.push('open '+id);return{ok:id!=='NO'};},time:(id,s)=>calls.push('time '+id+' '+s),close:id=>calls.push('close '+id),show:()=>calls.push('show'),hide:()=>calls.push('hide')}}};
const hostCan=w=>window.desktopClient.can.includes(w);
const fetch=async(url,init)=>{const m=url.split('.').pop();asked.push([m,JSON.parse(init.body).case,init.method]);const a=answers[m];if(a==='down')throw new Error('x');
 return{ok:!a.code,status:a.code?417:200,json:async()=>a.code?{code:a.code,_server_messages:JSON.stringify([JSON.stringify({message:a.says})])}:{message:a}};};
const wait=()=>new Promise(r=>setTimeout(r,5)),out={};const take=()=>calls.splice(0);
PART
(async()=>{const R=window.cloudFullRights;out.there=!!R;if(!R){console.log(JSON.stringify(out));return;}
out.refused=[await R.open('NO'),take()];out.opened=[await R.open('C1'),take()];
appShown[0]('drive');out.other=take();appShown[0]('admin');out.back=take();
boxes=[{hidden:false}];listeners[0]();out.menu=take();listeners[0]();out.same=take();boxes=[];listeners[0]();out.closed=take();
web=true;appShown[0]('admin');out.browser=take();web=false;appShown[0]('admin');take();
const beat=async a=>{answers.space=a;handlers.rights({type:'beat',case:'C1'});await wait();return take();};
out.beats=[await beat({state:'Open',left_s:null}),await beat({state:'Open',left_s:90}),await beat('down'),await beat({state:'Ended',left_s:null})];
await R.open('C1');take();out.unknown=await beat({code:'case_unknown',says:'no'});
const end=async a=>{await R.open('C1');take();answers.finish=a;handlers.rights({type:'end',case:'C1'});await wait();return[take(),said.splice(0)];};
out.ends=[await end({state:'Ended'}),await end({code:'signin_unavailable',says:'We could not check it.'}),await end('down')];
appShown[0]('admin');out.after=take();handlers.rights({type:'open',case:'C1'});out.reloaded=take();asked.length=0;answers.space={state:'Ended'};handlers.rights({type:'over',case:'C1'});await wait();out.over=[asked,take()];
console.log(JSON.stringify(out));})();
"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class FullRightsInTheWindow(unittest.TestCase):
    """The Desk's part of the space for the sign-in service (owner, 28 December 2026)."""

    def run_part(self, can):
        part = BLOCK[BLOCK.index("{const can=()=>hostCan('full-rights')"):BLOCK.index("/* An update is ready: the thin client's")]
        done = subprocess.run(['node', '-e', RIGHTS_PROBE.replace('CAN', json.dumps(can), 1).replace('PART', part, 1)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        return json.loads(done.stdout)

    def test_a_client_that_cannot_gets_nothing(self):
        self.assertEqual(self.run_part(['web', 'over-web']), {'there': False})

    def test_the_space_follows_the_desk_and_the_server(self):
        out = self.run_part(['full-rights'])
        self.assertEqual(out['refused'], [False, ['open NO']])
        self.assertEqual(out['opened'], [True, ['open C1', 'show']])
        self.assertEqual([out[k] for k in ('other', 'back', 'menu', 'same', 'closed', 'browser')], [['hide'], ['show'], ['hide'], [], ['show'], ['hide']])
        self.assertEqual(out['beats'], [['time C1 null'], ['time C1 90'], [], ['close C1']], 'no connection ends nothing: the client counts itself')
        self.assertEqual(out['unknown'], ['close C1'])
        self.assertEqual(out['ends'], [[['close C1'], []], [['close C1'], ['We could not check it.']], [['close C1'], []]])
        self.assertEqual((out['after'], out['reloaded']), ([], ['show']))
        self.assertEqual(out['over'], [[['space', 'C1', 'POST']], []])


class OnTheServer(unittest.TestCase):
    """Which lines may be kept: decided by what a line is about, failing closed."""
    MONEY = {'Purchase Order', 'Salary Slip'}

    def lines(self, decide=(), groups=None):
        return offline_copy.lines(decide, groups or {}, money=lambda doctype: doctype in self.MONEY)

    def test_a_line_about_money_or_pay_is_left_out(self):
        found = self.lines([{'key': 'a', 'doctype': 'Purchase Order', 'title': 'Example Supplier'},
                            {'key': 'b', 'doctype': 'Salary Slip', 'title': 'Slip'},
                            {'key': 'c', 'doctype': 'Leave Application', 'title': 'Asha', 'state': 'Open'}])
        self.assertEqual(found['inbox'], ['c'])

    def test_a_task_made_from_such_a_document_is_left_out(self):
        found = self.lines(groups={'today': [{'name': 'T1', 'title': 'Grease the crane'},
                                             {'name': 'T2', 'title': 'Call them', 'source_doctype': 'Purchase Order'}],
                                   'later': [{'name': 'T1', 'title': 'Grease the crane'}]})
        self.assertEqual(found['tasks'], ['T1'])

    def test_words_that_name_an_amount_or_pay(self):
        for text in ('Collect ₹5000', 'Rs. 500 from stores', 'INR 12', '500 rupees', '2 lakh advance', '3cr', '500/-',
                     '1,50,000 to vendor', '25k', 'balance 1500.50', 'Pay the vendor', 'Salary query', 'Amount to check'):
            self.assertTrue(offline_copy.speaks_of_money(text), text)
        for text in ('Grease the crane', 'HR-LAP-2026-00012', '3 cranes at Site 1', 'Paint the gate', 'Check 12 bolts',
                     'by 24-Dec-26', '', None):
            self.assertFalse(offline_copy.speaks_of_money(text), text)

    # The security review's examples (24 December 2026) and our own tries to get an amount past the filter.
    AMOUNTS = (
        'Advance 12500 to vendor', 'Release 5L for site', 'Loan request 20000', '12 500 for Ravi', '12.500 for Ravi',
        '12\'500', '12_500', '1 2 5 0 0', '12-500', '12·500', '5 lakh', '5lakh', '5-lakh', '2.5cr', '2.5 Cr.', '10k',
        '10 K', '5L-10L', '5Lrs', 'five L to site', 'ten k', 'twelve thousand to Ravi', 'half a million',
        'two hundred to Ravi', 'Advance fifty to Ravi', 'Advance 500', 'Loan 50', '१२५०० for Ravi',
        '१२५ to Ravi लाख', '５L', '１２５００', '12\u200b500', '5 la\u200bkh', '5К to Ravi', '𝟏𝟐𝟓𝟎𝟎', '⑤L', '❺ L', '5½L',
        '1e5 to Ravi', '12OOO to Ravi', '5,OOO to Ravi', '1O,OOO', 'Hand over 500', 'Advance March 2025',
        'Handed 2026 to vendor', '12500 on 24/12/2026', '24/12/2026 12500', '2500-24-12-2026', '2026-80', 'Rs_500',
        'RS.500', '₨500', 'Rupees five only', '20000/-', 'ADVANCE-12500', 'vendor-12500', 'VENDOR-12500',
        'To Ravi: 1,2500', 'To Ravi 12  .  500', 'Site 4 12500', 'Ravi12500', '12500Ravi', '5lac', '5 lacs',
        '5Lakhs', '3.5 mn', '5 hazar', 'పది వేలు', 'दस हजार', '500 due from Ravi', 'Bill 450', '20,000', '2,0000',
        '150.50', '₹', '1.25.000', '12, 500', '10:30:00', '12:500', '(12)(500)', '12/500', '25K/month', '25kpm',
        'Twelve five hundred', '5 l@kh', 'Release fifty', 'Release five', 'Rs5', 'INR5', 're. 1 only', '5lakhrupees',
        'fivelakh', '5 Ks', '5 thou', '450 per bag', '500/day', '@450', '500 only', '1 Lakh 20 thousand',
        'Rs.5,00,000', '2.5CR', '5\nlakh', '12\n500', '500 due 24 Dec', '24 Dec 12500', '12500 24 Dec 2026',
        'Dec 12500', 'Dec 20260', '10:30 12500', '1:2500', 'HR-12500', 'HR-LAP-2026-12500', 'FY 12500', '2026-27000',
        'Cash 9', '20 26 27',)
    HARMLESS = (
        'Grease the crane', 'HR-LAP-2026-00012', 'Check MAT-MR-2026-00031 on site', 'TASK-00012', 'PROJ-0001',
        '3 cranes at Site 1', 'Check 12 bolts', 'by 24-Dec-26', '24 Dec 2026', 'Visit on 24/12/2026',
        'Visit 2026-12-24 at 10:30', 'Audit FY 2026-27', 'Plan 2026-27', 'Safety walk Dec 2026',
        'December 24, 2026 visit', 'Meet at 10:30', 'Block 12 floor 3', 'Example Site 2', 'Report due 24 Dec',
        'Report due 24 Dec 2026', 'Müller visit', 'Room 101', 'Cable 5kg', '24 Dec and 26 Dec site visit',
        'Ravi and Asha at Gate 3', 'Plan the office move', 'Replace lamp, tower 2',)

    def test_no_known_way_of_writing_an_amount_gets_through(self):
        self.assertEqual([t for t in self.AMOUNTS if not offline_copy.speaks_of_money(t)], [])
        self.assertEqual([t for t in self.HARMLESS if offline_copy.speaks_of_money(t)], [])
        for text in self.AMOUNTS:
            item = {'key': 'a', 'name': 'T1', 'doctype': 'Leave Application', 'title': text}
            self.assertEqual(self.lines([item], {'today': [item]}), {'inbox': [], 'tasks': []}, text)

    def test_the_records_own_id_is_not_an_amount_and_a_typed_name_is_judged(self):
        found = self.lines([{'key': 'id', 'doctype': 'X', 'name': 'LVE-2026-12500', 'title': 'LVE-2026-12500'},
                            {'key': 'typed', 'doctype': 'X', 'name': 'VENDOR-12500'},
                            {'key': 'pay', 'doctype': 'X', 'name': 'ADVANCE-2026-12500'},
                            {'key': 'unseen', 'doctype': 'X', 'name': 'abc4821def', 'title': 'Paint the gate'}],
                           {'today': [{'name': 'TASK-12500', 'title': 'Paint', 'project': 'PROJ-0001'},
                                      {'name': 'TASK-00002', 'title': 'Paint', 'project': 'Gate 12500'}]})
        self.assertEqual(found, {'inbox': ['id', 'unseen'], 'tasks': ['TASK-12500']})

    def test_what_cannot_be_judged_is_not_kept(self):
        self.assertTrue(offline_copy.carries_money(None))
        self.assertTrue(offline_copy.carries_money('No Such Thing'))    # no site here: cannot be read
        self.assertTrue(offline_copy.carries_money('Payment Entry'))

    def test_the_judge_is_the_approvals_own(self):
        """The real `approvals` and `rules`, on the approvals tests' stand-in for Frappe (its own process: that
        stand-in replaces the module for good)."""
        code = '''
import json, types
from tests import test_app_approvals as site
from erpnext_drive_integrations.notifications import approvals
from erpnext_drive_integrations.team_tasks import offline_copy
field = lambda kind, options=None: site.Row(fieldname="f", fieldtype=kind, options=options)
types_ = {"Gate Pass": [field("Data")], "Note X": [field("Currency")], "Lines X": [field("Table", "Line")], "Line": [field("Currency")]}
site.fake.get_meta = lambda name: types.SimpleNamespace(fields=types_[name], get_table_fields=lambda: [f for f in types_[name] if f.fieldtype == "Table"])
approvals.amount_table = lambda: {"Admin Type": ("total", None)}
names = ["Gate Pass", "Leave Application", "Note X", "Lines X", "Unreadable", "Purchase Order", "Salary Slip", "Admin Type"]
print(json.dumps([n for n in names if not offline_copy.carries_money(n)]))
'''
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        self.assertEqual(json.loads(done.stdout.splitlines()[-1]), ['Gate Pass', 'Leave Application'])

    def test_at_most_fifty(self):
        self.assertEqual(len(self.lines([{'key': str(i), 'doctype': 'X'} for i in range(80)])['inbox']), 50)


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


CLIENT = """const SAID=[],ON={};const desktopClient={version:'v0.1',helper:()=>HELPER,notify:(...a)=>SAID.push(['notify',...a]),
unsaved:n=>SAID.push(['unsaved',n]),keepOffline:(i,t)=>SAID.push(['keep',i,t]),signedOut:()=>SAID.push(['signedOut']),
on:(e,f)=>{ON[e]=f;},restartForUpdate:()=>SAID.push(['restart'])};let HELPER=null;"""


@unittest.skipUnless(shutil.which('node'), 'needs node')
class InNode(unittest.TestCase):
    def test_counts_and_the_helper_as_the_program_gets_them(self):
        functions = BLOCK[:BLOCK.index('if(window.desktopClient&&!ownWindow){')]
        out = node(CLIENT + 'const window={desktopClient};' + functions + """
wcCount('approvals',2,false);wcCount('mail',0,false);wcCount('chat',4,false);wcCount('tasks',7,true);wcCount('tasks',3,false);
wcCount('mail',null);wcCount('other',2);const helpers=[];for(const h of [null,{base:'http://127.0.0.1:5123',token:'abc'},
{base:'http://10.0.0.1:5123',token:'abc'},{base:'http://127.0.0.1:5123/x',token:'abc'},{base:'http://127.0.0.1:5123',token:'a b'}]){HELPER=h;helpers.push(wcHelper());}
window.desktopClient={};wcCall('notify','mail',1);window.desktopClient=undefined;wcCall('signedOut');
console.log(JSON.stringify({said:SAID,helpers}));""")
        self.assertEqual(out['said'], [['notify', 'approval', 2], ['notify', 'mail', 0], ['notify', 'chat', 4],
                                       ['notify', 'task', 0], ['notify', 'task', 3]])
        self.assertEqual(out['helpers'], [None, {'base': 'http://127.0.0.1:5123', 'token': 'abc'}, None, None, None])

    def session(self, path='/', hidden=False, client=True, answers=(401,), cookie='', ticks=1):
        """The shared session script on the Desk's top page, its 5-second check run `ticks` times."""
        return node(CLIENT + """
const EVERY=[],GONE=[],ASKED=[];let NOW=1e9;Date.now=()=>NOW;const ANSWERS=%s;
const location={hostname:'erp.example.com',pathname:%s,search:'',replace:u=>GONE.push(u),assign:u=>GONE.push(u)};
const document={cookie:%s,visibilityState:%s,getElementById:()=>null,querySelectorAll:()=>[],addEventListener(){},body:{replaceChildren(){}},documentElement:{classList:{},style:{}}};
const sessionStorage={clear(){}},localStorage={clear(){},getItem:()=>null},history={};
const window={desktopClient:%s};window.self=window.top=window;globalThis.window=window;
const addEventListener=()=>{},matchMedia=()=>({matches:false,addEventListener(){}});
const setInterval=(f,ms)=>{EVERY.push([f,ms]);};
const fetch=async u=>{ASKED.push(u);const s=ANSWERS[Math.min(ASKED.length-1,ANSWERS.length-1)];return{status:s,json:async()=>({message:{authenticated:s===200}})};};
%s
(async()=>{const check=(EVERY.find(e=>e[1]===5000)||[])[0];for(let i=0;check&&i<%d;i++){await check();NOW+=5000;}
console.log(JSON.stringify({said:SAID,gone:GONE,asked:ASKED.length,ended:!!window.__cloudSessionEnded}));process.exit(0);})();"""
                    % (json.dumps(list(answers)), json.dumps(path), json.dumps(cookie), json.dumps('hidden' if hidden else 'visible'),
                       'desktopClient' if client else 'undefined', SESSION, ticks))

    def test_a_session_ended_elsewhere_is_told_also_while_put_away(self):
        for hidden in (False, True):
            out = self.session(hidden=hidden)
            self.assertEqual(out['said'], [['signedOut']] + ([['notify', 'signin', 1]] if hidden else []))
            self.assertEqual(out['gone'], ['/signed-out'])
            self.assertTrue(out['ended'])

    def test_the_end_is_said_once_and_only_for_an_end_from_elsewhere(self):
        said = self.session(hidden=True, ticks=30)['said']
        self.assertEqual(said, [['signedOut'], ['notify', 'signin', 1]])
        self.assertEqual(self.session(hidden=True, cookie='cloud_logout_pending=1')['said'], [['signedOut']], 'their own sign-out')
        self.assertEqual(self.session(hidden=True, client=False, ticks=3)['said'], [])
        self.assertIn("if (kind === 'signin') check();", SESSION)

    def test_while_put_away_it_asks_once_a_minute(self):
        self.assertEqual(self.session(hidden=True, answers=(200,), ticks=13)['asked'], 2)
        self.assertEqual(self.session(hidden=False, answers=(200,), ticks=13)['asked'], 13)

    def test_a_hidden_pc_browser_is_not_checked_as_before(self):
        self.assertEqual(self.session(hidden=True, client=False)['asked'], 0)

    def test_the_other_ways_out(self):
        self.assertEqual(self.session(cookie='cloud_logout_pending=1')['said'], [['signedOut']])
        self.assertEqual(self.session(path='/login')['said'], [['signedOut']])


SHORTCUTS = [{'name': a['name'], 'keys': [{k: v for k, v in line.items() if k != 'code'} for line in a['keys']]}
             for a in json.loads((ROOT / 'erpnext_drive_integrations/portal/shortcuts.json').read_text(encoding='utf-8'))['apps']]


CHAT_FILES = {}      # P181: what the server says of files sent in Chat (tests/test_desk_chat_files.py)


def render(apps, commands=(), name=None):
    """The page as the server renders it: its few template marks, worked out here."""
    kept = []
    page = re.sub(r'\{% raw %\}(.*?)\{% endraw %\}', lambda m: (kept.append(m.group(1)), '\0%d\0' % (len(kept) - 1))[1], PAGE, flags=re.S)
    page = re.sub(r'\{#.*?#\}', '', page, flags=re.S)
    links = ''.join('<a href="%s" data-app-id="%s" title="%s" aria-label="%s"><img src="x.svg" alt=""></a>'
                    % (a['url'], a['id'], a['name'], a['name']) for a in apps if a['id'] not in ('mail', 'chat'))
    page = re.sub(r'\{% for app in portal_apps.*?\{% endfor %\}', lambda m: links, page, flags=re.S)
    dots = ''.join('<button type="button" data-colour-choice="%s" title="%s"><i></i></button>' % (c, c.title()) for c in ('unformat', 'ocean'))
    page = re.sub(r'\{% for id, name in desk_colours.*?\{% endfor %\}', lambda m: dots, page, flags=re.S)
    true = {'web_app', 'not own_window'}
    inner = re.compile(r'\{% if ([^%]*?) %\}((?:(?!\{% if ).)*?)\{% endif %\}', re.S)
    while inner.search(page):
        page = inner.sub(lambda m: (m.group(2).split('{% else %}') + [''])[0 if m.group(1) in true else 1], page)
    data = {'portal_apps': apps, '(web_app or {})': {'downloads_check_seconds': 4, 'handover_max_mb': 100},
            '(file_tabs or {})': {'files_open_max': 4}, '(thinclient_sessions or {})': {'user': 'asha@example.net', 'csrf': 'c'},
            '(chat_files or {})': CHAT_FILES, '(locale or {})': {}, '(own_accounts or {})': {'mail': ['asha@example.net'], 'chat': ['asha.r'], 'drive': ['asha'], 'dms': ['asha']}, '(screen_name or {})': name or {}, '(shortcuts or [])': SHORTCUTS, '(desk_commands or [])': list(commands)}
    page = re.sub(r'\{\{ ([^{}]*(?:\{\}[^{}]*)?) \| tojson \}\}', lambda m: json.dumps(data[m.group(1)]), page)
    page = re.sub(r'\{\{ user_name \| e \}\}', 'Asha Rao', page)
    page = re.sub(r'\{\{.*?\}\}', '', page)
    assert '{%' not in page and '{{' not in page
    return re.sub('\0(\\d+)\0', lambda m: kept[int(m.group(1))], page)


APPS = [{'id': 'erpnext', 'name': 'ERP', 'url': '/desk/setup/home', 'logo': 'x'},
        {'id': 'drive', 'name': 'Drive', 'url': 'https://drive.example.com/files/spaces/projects', 'logo': 'x'},
        {'id': 'mail', 'name': 'Mail', 'url': 'https://mail.example.com/mail/folder/inbox', 'logo': 'x'},
        {'id': 'chat', 'name': 'Chat', 'url': 'https://chat.example.com/', 'logo': 'x', 'calls': True}]
# The stand-in for an application's page: ready, its count, its unsaved work, the page it was told to open, and the Desk's
# keys handed over once the Desk said it has them, with the same text as in the real pages.
DESK_KEY = SCRIPT[SCRIPT.index('/* DESK-KEYS-BEGIN */'):SCRIPT.index('/* DESK-KEYS-END */')]
APP_PAGE = """<!doctype html><title>app</title><input id="f"><script>
const kind=location.hostname.split('.')[0],tell=m=>parent.postMessage(Object.assign({source:'cloud-session'},m),'https://erp.example.com');
addEventListener('message',e=>{const t=e.data&&e.data.type;if(t==='notifications?'&&kind==='mail')tell({type:'notifications',items:[{title:'3 unread in the inbox',path:'/'}]});
if(t==='notifications?'&&kind==='chat')tell({type:'notifications',items:[],unread:4});if(t==='unsaved?'&&!window.SILENT)tell({type:'unsaved',value:window.DIRTY===true||(kind==='mail'&&!!window.name.length&&document.title==='dirty')});
if(kind==='drive'&&(t==='ls-save'||t==='save-download')){(window.GAVE=window.GAVE||[]).push([e.data.name,e.data.buffer.byteLength]);
tell(Object.assign({type:t==='ls-save'?'ls-saved':'download-saved',id:e.data.id},window.DRIVE_SAYS||{ok:true,name:e.data.name,scan:'clean'}));}
if(t==='signout')tell({type:'logout'});if(t==='localsend')document.title='localsend '+e.data.on;});
let on=false;const up=key=>top.postMessage({source:'cloud-desk-keys',type:'key',key},'https://erp.example.com');addEventListener('message',e=>{if(e.data&&e.data.type==='keys')on=e.data.on;if(e.data&&e.data.type==='open')window.OPENED=e.data.path;});
addEventListener('keydown',e=>{const k=on?deskKey(e):'';if(k){e.preventDefault();if(k!=='none')up(k);}},true);addEventListener('keyup',e=>{if(on&&e.key==='Control')up('ctrl-up');},true);
deskField(window,()=>on);tell({type:'ready',signedIn:true});""" + DESK_KEY + '</script>'
HOME = {'ok': True, 'cards': {'approvals': {'count': 2}, 'mail': {'unread': 0, 'lines': []}, 'chat': {'mentions': 0, 'lines': []}},
        'decide': [{'key': 'a', 'kind': 'approval', 'title': 'Leave of a colleague', 'state': 'Open', 'path': '/desk/x'},
                   {'key': 'b', 'kind': 'approval', 'title': 'Example Supplier', 'state': 'Pending', 'path': '/desk/y'}],
        'work': {'groups': {'overdue': [{'name': 'T1', 'title': 'Grease the crane', 'project': 'Site 1', 'days_late': 1, 'state': 'Open'}],
                            'later': [{'name': 'T2', 'title': 'Pay 500', 'state': 'Open'}]}},
        'inform': [], 'dashboards': [], 'can_team': False, 'offline': {'inbox': ['a'], 'tasks': ['T1']}}
PROGRAM = """(()=>{if(window.top!==window||location.origin!=='https://erp.example.com')return;window.SAID=[];window.ON={};window.HELPER=null;window.AWAY=false;
Object.defineProperty(document,'hidden',{get:()=>window.AWAY});
Object.defineProperty(window,'desktopClient',{value:Object.freeze({version:'v0.1',can:Object.freeze(window.CAN||['lock','keys-1225']),lock:()=>{SAID.push(['lock']);return Promise.resolve({ok:window.LOCKS!==false});},helper:()=>window.HELPER,notify:(k,n)=>{SAID.push(['notify',k,n]);},
unsaved:n=>{SAID.push(['unsaved',n]);},keepOffline:(i,t)=>{SAID.push(['keep',i,t]);},signedOut:()=>{SAID.push(['signedOut']);window.OUT&&window.OUT();},on:(e,f)=>{ON[e]=f;},restartForUpdate:()=>{SAID.push(['restart']);},...(window.EXTRA||{})})});})();"""
ANSWER_PAGE = (ROOT / 'erpnext_drive_integrations/www/mail_signed_in.html').read_text(encoding='utf-8')


def silent(route, says, steps):
    """The sign-in service's answer to the Desk's hidden question (askSignIn). yes, no: it sends the frame on to our page; the picture that never
    comes keeps this step from counting as loaded, as a real redirect does. refused: a page of its own that nobody can read, while it runs (slow: its pictures
    don't come).
    blocked: it can't be reached."""
    url = route.request.url
    if url.endswith('/.well-known/openid-configuration'):
        return route.abort() if says == 'blocked' else route.fulfill(status=503 if says == 'broken' else 200, content_type='application/json', body='{}',
                                                                      headers={'Access-Control-Allow-Origin': '*'})
    if '/application/o/authorize/' not in url:
        return steps.append(route)
    if says == 'blocked':
        return route.abort()
    if says in ('refused', 'broken'):
        return route.fulfill(status=403, content_type='text/html', body='Refused.')
    if says == 'slow':
        return route.fulfill(status=403, content_type='text/html', body='Refused.<img src="https://sso.example.com/never">')
    answer = {'yes': 'code=' + 'c' * 32, 'no': 'error=login_required', 'other': 'error=server_error', 'strange': 'error=login_required&state=x'}[says]
    return route.fulfill(status=200, content_type='text/html', body='<script>location.replace("https://erp.example.com/mail-signed-in?%s&state="+'
                         'new URLSearchParams(location.search).get("state"))</script><img src="https://sso.example.com/never">' % answer)


BROWSER = "Object.defineProperty(document,'hidden',{get:()=>window.AWAY===true});"


@unittest.skipUnless(CHROME and sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    """The whole page, headless; nothing leaves this computer (every request is answered here)."""

    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch(executable_path=CHROME, headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()

    def desk(self, client=True, query='', apps=APPS, commands=(), own=None, first='', name=None):
        """own: the page of the business system's frame; first: a script before the program's."""
        whole = render(apps, commands, name)
        context = self.browser.new_context(viewport={'width': 1280, 'height': 800})
        self.addCleanup(context.close)
        page = context.new_page()
        self.asked, self.out, self.errors = [], [], []
        self.status = {'available': True, 'signed_in': True, 'full_name': 'Asha Rao', 'incoming': [], 'received': []}
        self.made, self.names, self.held, self.erp_down, self.peers = 0, {}, None, False, []
        self.erp = getattr(self, 'erp', {})     # the ERP's answer for the end of a call's name: a value, or a function of its body
        page.expose_function('OUT', lambda: self.out.append(1))
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.clock.install()

        steps = []
        page.waiting = set()    # asked and not answered yet, but for those a test holds back
        page.on('request', lambda r: page.waiting.add(r) if '/api/' in r.url or '//127.0.0.1' in r.url else None)
        for over in ('requestfinished', 'requestfailed'):
            page.on(over, lambda r: page.waiting.discard(r))

        def answer(route):
            url, method = route.request.url, route.request.method
            self.asked.append((method, url, route.request.headers.get('x-thinclient-web-token'), route.request.post_data))
            send = lambda body: route.fulfill(status=200, content_type='application/json', body=json.dumps(body),
                                              headers={'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'})
            for name, says in self.erp.items():
                if '/api/method/' in url and url.split('?')[0].endswith(name):
                    return send({'message': says(json.loads(route.request.post_data or '{}')) if callable(says) else says})
            if '/localsend/received/' in url and method == 'GET':
                return route.fulfill(status=200, body=b'four', headers={'Access-Control-Allow-Origin': '*'})
            if url.endswith('/session/status'):
                return send({'device': 'PC-12', 'next_id': 'a' * 32, 'current': None})
            if '.peer_statement' in url:
                self.made += 1
                return send({'message': {'ok': True, 'statement': 'S%042d' % self.made, 'expires_in': 600}})
            if '.check_statement' in url:
                body = json.loads(route.request.post_data)
                if self.held is not None:
                    page.waiting.discard(route.request)
                    return self.held.append((route, send))
                if self.erp_down:
                    return route.abort()
                name = self.names.get((body['statement'], body['address']))
                return send({'message': {'ok': True, 'full_name': name} if name else {'ok': False}})
            if 'client_renewal' in url:
                return send({'message': {'ok': True, 'challenge': 'c' * 64} if url.endswith('.challenge') else {'ok': True}})
            if url.endswith('/updates/status'):
                return send({'machine_key': 'ab' * 16, 'version': '1.2.3', 'last_good': '2027-01-10T12:00:00Z', 'reason': 'ok'})
            if url.endswith('/renewal/proof'):
                return send({'name': 'wc-0a1b2c3d', 'machine_key': 'ab' * 16, 'signature': 'ef' * 64})
            if url.endswith('/localsend/peers'):
                return send({'peers': self.peers})
            if 'windows_ticket' in url:
                return send({'message': {'ok': True, 'ticket': 'v1.x.y'}})
            if '//127.0.0.1' in url and url.endswith(('/downloads', '/files')):
                return send([])
            if '//127.0.0.1' in url:
                return send(self.status if url.endswith('/status') else {})
            if 'desk.counts' in url:
                return send({'message': {'approvals': 2, 'tasks': 5, 'overdue': 1}})
            if 'inbox.home' in url:
                return send({'message': HOME})
            if '/api/' in url:
                return send({'message': {'items': []}})
            if 'inbox.js' in url:
                return route.fulfill(status=200, content_type='text/javascript; charset=utf-8', body=INBOX)
            if '//sso.example.com/' in url:
                return silent(route, getattr(self, 'sso', 'yes'), steps)
            if '//erp.example.com/mail-signed-in' in url:
                while steps:
                    steps.pop().abort()
                return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=ANSWER_PAGE)
            if 'erp.example.com/place_holder' in url:
                return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=whole)
            if '/assets/' in url or url.endswith('.svg'):
                return route.fulfill(status=404, body='')
            if own and '//erp.example.com/' in url:
                return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=own)
            return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=APP_PAGE)
        context.route('**/*', answer)
        page.add_init_script(first + (PROGRAM if client else BROWSER))
        page.set_default_timeout(5000)
        page.goto('https://erp.example.com/place_holder' + query)
        self.run_on(page, 20000)
        return page

    @staticmethod
    def run_on(page, ms):
        """The page's clock goes on by ms, second by second. Its answers come in real time, on a busy computer later than
        many of its seconds, so each second waits for them (P198: the question was still empty once on GitHub)."""
        for _ in range(max(1, ms // 1000)):
            page.clock.run_for(1000)
            page.wait_for_timeout(15)
            for _ in range(500):
                if not page.waiting:
                    break
                page.wait_for_timeout(10)

    def said(self, page, name):
        return [s[1:] for s in page.evaluate('SAID') if s[0] == name]

    def local(self):
        return [a for a in self.asked if '//127.0.0.1' in a[1]]

    def test_nothing_of_the_thin_client_shows_or_is_called(self):
        page = self.desk(query='?thinclient=1')
        for name in ('ph-tray', 'ph-web', 'ph-tc-line'):
            self.assertFalse(page.locator('#' + name).is_visible(), name)
        self.assertTrue(self.said(page, 'notify'), 'the page runs')
        self.assertEqual(self.local(), [], 'the helper is not connected: no call at all')
        self.assertNotIn('cloud_thinclient', page.evaluate('document.cookie'))
        self.assertEqual(self.errors, [])

    def test_counts_go_on_while_it_is_put_away_and_a_click_opens_the_place(self):
        page = self.desk()
        latest = {k: n for k, n in self.said(page, 'notify')}
        self.assertEqual(latest, {'approval': 2, 'task': 1, 'mail': 3, 'chat': 4})
        page.evaluate('AWAY=true;SAID.length=0')
        self.asked.clear()
        self.run_on(page, 121000)
        self.assertEqual({k for k, _ in self.said(page, 'notify')}, {'approval', 'task', 'mail', 'chat'})
        self.assertIn(sum('desk.counts' in a[1] for a in self.asked), (2, 3), 'once a minute, no more')
        page.evaluate("AWAY=false;ON.open('mail')")
        self.assertEqual(page.evaluate('location.hash'), '#mail')
        page.evaluate("ON.open('approval')")
        self.assertFalse(page.evaluate("document.body.classList.contains('ph-active')"))
        page.evaluate("ON.open('nonsense')")
        self.assertEqual(self.errors, [])

    def test_the_last_read_lists_only_as_the_server_allows(self):
        page = self.desk()
        self.assertTrue(any('inbox.home?offline=1' in a[1] for a in self.asked))
        kept = self.said(page, 'keep')
        self.assertEqual(kept[0], [[], []], 'a Desk opened for another person clears what was kept')
        self.assertEqual(kept[-1], [[{'title': 'Leave of a colleague', 'detail': 'Approval · Open'}],
                                    [{'title': 'Grease the crane', 'detail': 'Site 1 · 1 day late · Open'}]])

    def test_unsaved_work_and_the_sign_out(self):
        page = self.desk()
        self.assertEqual(self.said(page, 'unsaved'), [[[]]])
        mail = next(f for f in page.frames if 'mail.example' in f.url)
        mail.evaluate("document.title='dirty'")
        self.run_on(page, 6000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [['Mail']])
        mail.evaluate("document.title='x'")
        self.run_on(page, 6000)
        self.assertEqual(self.said(page, 'unsaved')[-1], [[]])
        self.assertEqual(self.out, [])
        page.click('#ph-user')
        page.click('#ph-signout')
        self.run_on(page, 4000)
        self.assertTrue(self.out, 'signedOut')
        self.assertTrue(any('finish_logout' in a[1] for a in self.asked))

    def test_localsend_over_the_programs_helper(self):
        page = self.desk()
        self.status['incoming'] = [{'id': 'o1', 'from': {'alias': 'ravi'}, 'files': [{'name': 'plan.pdf', 'size': 2048}]}]
        page.evaluate("HELPER={base:'http://127.0.0.1:5123',token:'tok'};ON.helper()")
        self.run_on(page, 3000)
        self.assertEqual(page.locator('#ph-notice-text').inner_text().split(), 'LS_ravi wants to send you plan.pdf (2 KB).'.split())
        page.click('#ph-notice-acts >> text=Accept')
        self.status['incoming'], self.status['received'] = [], [{'id': 'f1', 'name': 'plan.pdf'}]
        self.run_on(page, 5000)
        drive = next(f for f in page.frames if 'drive.example' in f.url)
        self.assertEqual(drive.evaluate('window.GAVE'), [['plan.pdf', 4]], 'Drive got the bytes, once')
        self.assertEqual(page.locator('#ph-notice-text').inner_text(), 'Saved to Drive → Downloads: plan.pdf')
        self.assertTrue(all(re.match('http://127.0.0.1:5123/(localsend|session|renewal|updates)/', a[1]) for a in self.local()))
        begun = [json.loads(a[3]) for a in self.local() if a[1].endswith('/session/begin') and a[0] == 'POST']
        self.assertEqual(begun, [{'session_id': 'a' * 32, 'ticket': 'v1.x.y', 'profile': 'work', 'user': 'asha@example.net'}])
        tickets = lambda: [json.loads(a[3]) for a in self.asked if 'windows_ticket' in a[1]]
        self.assertEqual(tickets(), [{'device': 'PC-12'}])
        self.assertEqual({a[2] for a in self.local() if a[0] != 'OPTIONS'}, {'tok'})
        paths = [(a[0], a[1].split('/localsend')[1]) for a in self.local() if '/localsend' in a[1]]
        self.assertIn(('POST', '/incoming/o1/accept'), paths)
        self.assertEqual(paths.count(('POST', '/received/f1/saved')), 1)
        self.assertEqual(paths.count(('GET', '/received/f1')), 1)
        self.run_on(page, 31000)
        self.assertEqual(len(tickets()), 1)
        page.clock.fast_forward(1800000)
        self.run_on(page, 61000)
        self.assertEqual(len(tickets()), 2, 'renewed after 30 minutes')
        page.evaluate('HELPER=null;ON.helper()')
        self.run_on(page, 1000)
        self.asked.clear()
        self.run_on(page, 5000)
        self.assertEqual(self.local(), [])

    HELPER = "HELPER={base:'http://127.0.0.1:5123',token:'tok'};ON.helper()"
    THEIRS = 'T' * 43

    def offer(self, **over):
        return dict({'id': 'o1', 'from': {'alias': 'ravi', 'address': '100.64.0.9'}, 'verified': False, 'statement': self.THEIRS,
                     'files': [{'name': 'plan.pdf', 'size': 2048}]}, **over)

    def question(self, page):
        return (' '.join(page.locator('#ph-notice-text').inner_text().split()),
                page.locator('#ph-notice-text .ph-ls-mark').get_attribute('aria-label'))

    def test_the_question_never_waits_for_the_erps_answer(self):
        page = self.desk()
        self.status['incoming'], self.held = [self.offer()], []
        self.names[(self.THEIRS, '100.64.0.9')] = 'Ravi Kumar'
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        self.assertEqual(self.question(page), ('LS_ravi wants to send you plan.pdf (2 KB).', 'unverified'))
        self.assertEqual(len(self.held), 1, 'asked once, not at every reading')
        (route, send), self.held = self.held[0], None
        self.assertEqual(json.loads(route.request.post_data), {'statement': self.THEIRS, 'address': '100.64.0.9'})
        send({'message': {'ok': True, 'full_name': 'Ravi Kumar'}})
        self.run_on(page, 1000)
        self.assertEqual(self.question(page), ('Ravi Kumar wants to send you plan.pdf (2 KB).', 'verified'))
        self.erp_down = True
        self.run_on(page, 125000)
        self.assertEqual(self.question(page)[1], 'unverified', 'asked again after 2 minutes; an error takes the tick back')
        self.assertEqual(self.errors, [])

    def test_no_tick_without_the_erps_yes(self):
        page = self.desk()
        page.evaluate(self.HELPER)
        for over in ({}, {'statement': ''}, {'statement': None}, {'statement': 'x y' * 9}, {'full_name': 'Ravi Kumar'},
                     {'from': {'alias': 'ravi'}}, {'from': {'alias': 'ravi', 'address': '100.64.0.10'}}):
            self.names = {(self.THEIRS, '100.64.0.9'): 'Ravi Kumar'} if 'from' in over else {}
            self.status['incoming'] = [self.offer(id='o%d' % len(json.dumps(over)), **over)]
            self.run_on(page, 3000)
            self.assertEqual(self.question(page), ('LS_ravi wants to send you plan.pdf (2 KB).', 'unverified'), over)

    def test_the_send_list(self):
        page = self.desk()
        a, b, c = '100.64.0.9', '100.64.0.10', '100.64.0.11'
        self.peers = [{'to': 'f1@' + a, 'alias': 'ravi', 'address': a, 'statement': 'A' * 43, 'verified': False},
                      {'to': 'f2@' + b, 'alias': 'asha', 'address': b, 'statement': 'B' * 43, 'verified': False},
                      {'to': 'f3@' + c, 'alias': 'liar', 'address': a, 'statement': 'A' * 43, 'verified': False},
                      {'to': 'f4@100.64.0.12', 'alias': 'tc', 'address': '100.64.0.12', 'verified': True, 'full_name': 'Meena S'}]
        self.names = {('A' * 43, a): 'Ravi Kumar'}
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        page.evaluate("ON.open('mail')")
        drive = next(f for f in page.frames if 'drive.example' in f.url) if any('drive.example' in f.url for f in page.frames) else None
        if drive is None:
            page.evaluate("location.hash='#drive'")
            page.locator('[data-app-id="drive"]').click()
            self.run_on(page, 2000)
            drive = next(f for f in page.frames if 'drive.example' in f.url)
        drive.evaluate("parent.postMessage({source:'cloud-session',type:'ls-send',file:{id:'x',name:'plan.pdf',size:5}},'https://erp.example.com')")
        self.run_on(page, 4000)
        rows = [(r.inner_text().strip(), r.locator('.ph-ls-mark').get_attribute('aria-label'))
                for r in page.locator('#ph-ls-list .ph-row').all()]
        self.assertEqual(sorted(rows), [('LS_asha', 'unverified'), ('LS_liar', 'unverified'), ('Meena S', 'verified'),
                                        ('Ravi Kumar', 'verified')])
        self.assertEqual(sum('.check_statement' in x[1] for x in self.asked), 2, 'one question for each, not at every reading')

    def test_our_statement_goes_to_the_helper_every_five_minutes(self):
        page = self.desk()
        self.status.update(address='', full_name='')
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        self.assertEqual(self.made, 0, 'no address yet')
        self.status.update(address='100.64.0.7', full_name='Asha Rao')
        self.run_on(page, 3000)
        handed = lambda: [json.loads(x[3])['statement'] for x in self.local() if x[1].endswith('/localsend/statement') and x[0] == 'POST']
        for _ in range(10):     # the helper's answer comes in real time; a busy computer is later than the page's clock
            if handed():
                break
            self.run_on(page, 1000)
        self.assertEqual(handed(), ['S%042d' % 1])
        self.assertEqual([json.loads(x[3]) for x in self.asked if '.peer_statement' in x[1]], [{'address': '100.64.0.7'}])
        page.evaluate('AWAY=true')
        self.run_on(page, 290000)
        self.assertEqual(len(handed()), 1)
        self.run_on(page, 15000)
        self.assertEqual(len(handed()), 2, 'also while put away')

    def test_an_offer_while_put_away(self):
        page = self.desk()
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        page.evaluate('AWAY=true;SAID.length=0')
        files = lambda: [n for k, n in self.said(page, 'notify') if k == 'file']
        self.status['incoming'] = [self.offer()]
        self.run_on(page, 7000)
        self.assertEqual(files(), [1], 'told once')
        self.status['incoming'] = [self.offer(id='o2')]
        self.run_on(page, 3000)
        self.assertEqual(files(), [1, 0, 1], 'another one in its place is new')
        page.evaluate("AWAY=false;ON.open('file')")
        self.run_on(page, 1000)
        self.assertTrue(page.locator('#ph-notice-acts >> text=Accept').is_visible())
        self.assertTrue(page.locator('#ph-notice-acts >> text=Decline').is_visible())
        self.status['incoming'] = []
        self.run_on(page, 3000)
        self.assertEqual(files(), [1, 0, 1, 0])
        self.assertFalse(page.locator('#ph-notice').is_visible())

    def test_the_approval_is_renewed_quietly(self):
        page = self.desk()
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        calls = [(x[1].rsplit('.', 1)[-1] if 'client_renewal' in x[1] else 'proof', json.loads(x[3])) for x in self.asked
                 if x[0] == 'POST' and ('client_renewal' in x[1] or x[1].endswith('/renewal/proof'))]
        self.assertEqual(calls, [('challenge', {}), ('proof', {'challenge': 'c' * 64}),
                                 ('renew', {'challenge': 'c' * 64, 'machine_key': 'ab' * 16, 'name': 'wc-0a1b2c3d',
                                            'signature': 'ef' * 64})])
        self.assertFalse(page.locator('#ph-notice').is_visible())

    def test_the_erp_hears_how_the_updater_is_doing(self):
        page = self.desk()
        page.evaluate(self.HELPER)
        self.run_on(page, 3000)
        said = [json.loads(x[3]) for x in self.asked if x[1].endswith('.desktop_updates.api.pc_told')]
        self.assertEqual(said, [{'machine_key': 'ab' * 16, 'version': '1.2.3', 'last_good': '2027-01-10T12:00:00Z', 'reason': 'ok'}])

    def test_the_update_notice(self):
        page = self.desk()
        page.evaluate("ON.update({version:'v0.2'});ON.update({version:'v0.2'})")
        card = page.locator('#ph-wc-update')
        self.assertEqual(card.locator('p').inner_text(), 'An update is ready. Restart to finish it.')
        self.assertEqual(card.locator('button').all_inner_texts(), ['Restart now', 'Later'])
        card.locator('button').nth(1).click()
        page.evaluate("ON.update({version:'v0.2'})")
        self.assertEqual(card.count(), 0, 'Later hides it, also when the program says so again')
        page.clock.fast_forward(4 * 3600 * 1000 + 1000)
        page.wait_for_timeout(50)
        self.assertEqual(card.count(), 1)
        card.locator('button').nth(0).click()
        self.assertEqual(len(self.said(page, 'restart')), 1)

    def test_the_strip_from_the_desk_and_from_inside_an_application(self):
        page = self.desk()
        page.evaluate("ON.open('mail');ON.open('chat')")
        page.evaluate("dispatchEvent(new Event('x'));document.dispatchEvent(new KeyboardEvent('keydown',{key:'`',code:'Backquote',ctrlKey:true,bubbles:true}))")
        self.run_on(page, 1000)
        self.assertTrue(page.locator('#ph-switcher').is_visible())
        self.assertNotIn('Calculator', page.locator('#ph-switcher').inner_text())
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keyup',{key:'Control',bubbles:true}))")
        self.assertEqual(page.evaluate('location.hash'), '#mail')
        mail = next(f for f in page.frames if 'mail.example' in f.url)
        mail.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'`',code:'Backquote',ctrlKey:true,bubbles:true}))")
        self.run_on(page, 1000)
        self.assertTrue(page.locator('#ph-switcher').is_visible())

    def test_a_pc_browser_is_as_before(self):
        page = self.desk(client=False)
        self.assertEqual(self.local(), [])
        self.assertTrue(any(a[1].endswith('inbox.home') for a in self.asked))
        self.assertFalse(any('offline=1' in a[1] for a in self.asked))
        page.evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'`',code:'Backquote',ctrlKey:true,bubbles:true}))")
        self.run_on(page, 1000)
        self.assertFalse(page.locator('#ph-switcher').is_visible())
        page.evaluate('AWAY=true')
        self.asked.clear()
        self.run_on(page, 121000)
        self.assertFalse([a for a in self.asked if 'desk.counts' in a[1]])
        self.assertEqual(self.errors, [])

    def test_only_the_chat_gets_camera_microphone_and_screen(self):
        """Element shows its call in a frame of its own inside the Desk's chat frame; the real rules of the browser, asked in
        each frame. Element's call frame comes from the chat's own address (integrations/chat/element-config.json names no
        other) or from another one, and passes the three on itself, as Element does."""
        page = self.desk()
        page.evaluate("ON.open('chat');ON.open('mail')")
        self.run_on(page, 2000)
        features = ['camera', 'microphone', 'display-capture']
        may = lambda frame: [f for f in features if frame.evaluate('f=>document.featurePolicy.allowsFeature(f)', f)]

        def frame(part):
            for _ in range(100):
                found = [f for f in page.frames if part in f.url]
                if found:
                    return found[0]
                page.wait_for_timeout(50)
            self.fail(part + ' did not load')
        for host in ('chat.example.com', 'call.example.net'):
            frame('chat.example.com/').evaluate("""u=>{const f=document.createElement('iframe');
                f.allow='microphone; camera; display-capture;';f.src=u;document.body.append(f);}""", 'https://%s/call-widget' % host)
            self.run_on(page, 1000)
            self.assertEqual(may(frame(host + '/call-widget')), features, host)
        self.assertEqual(may(frame('chat.example.com/')), features)
        others = [f for f in page.frames if f is not page.main_frame and 'chat.example' not in f.url and 'call-widget' not in f.url]
        self.assertTrue(others)
        for other in others:
            self.assertEqual(may(other), [], other.url)
        mail = frame('mail.example')
        mail.evaluate("f=document.createElement('iframe');f.allow='microphone; camera; display-capture';f.src='https://call.example.net/from-mail';document.body.append(f)")
        self.run_on(page, 1000)
        self.assertEqual(may(frame('from-mail')), [], 'an application without calls cannot pass them on')


class Pinned(unittest.TestCase):
    def test_no_way_round_the_thin_client_only_group(self):
        """The Desk's server code takes no word from the program: the group is refused by the sign-in service."""
        for name in ('portal/sso.py', 'www/place_holder.py', 'team_tasks/inbox.py'):
            text = (ROOT / 'erpnext_drive_integrations' / name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'(?i)desktop.?client|user.agent', name)

    def test_open_in_its_own_window_is_not_offered(self):
        self.assertIn('if(t.closable&&t.own&&!thinClient&&!window.desktopClient){', SCRIPT)


if __name__ == '__main__':
    unittest.main()
