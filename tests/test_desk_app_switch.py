"""P277 additions of 20 December 2026 (owner: "ALL GOES INTO THIS BUILD. I NEED IT TODAY"), thin clients only:

| Situation | What shows | Choices |
| Alt+Tab, Alt held | A strip in the middle of the screen: the applications' icons and names, most recent first, the chosen one marked | Tab: next; Shift+Tab: back; let go of Alt: switch; Escape: close without switching |
| A quick Alt+Tab | Nothing (no strip) | Swaps the two most recent applications |
| The person's menu | "Desk N · Thin client v1.N" on one line at the top ("Desk N" only with 2 or more desks; the version only when known) | — |

On a PC the computer keeps Alt+Tab and the menu has no such line. The applications in frames (Drive, Mail, Chat,
Documents, the business system, the editor) pass Alt+Tab, Alt+Shift+Tab and the release of Alt to the Desk:
{source:'cloud-desk-keys', type:'app-switch', key:'tab'|'alt-up', back}.

~~Changed 24 December 2026 (P198): Ctrl+Tab replaces Alt+Tab, no step back.~~
Changed 25 December 2026 (owner, P198, third build): Ctrl + the key above Tab opens the strip, with Shift backwards, and
"User", the person's menu, is its last stop; Ctrl+Tab now moves between tabs. The frames pass
{source:'cloud-desk-keys', type:'key', key}; tests/test_desk_keys.py presses the keys in a real browser. The Calculator is
always in the list (after the other applications until first used). The thin client hands the Desk tc_desk and
tc_version as window.thinclientInfo with the event "thinclient-info" (its consent extension, as P219's token). The Web
window is in the list while it is open.
Written with AI assistance.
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
SWITCH_MODEL = SCRIPT[SCRIPT.index('/* P277-SWITCH-BEGIN */'):SCRIPT.index('/* P277-SWITCH-END */')]
SWITCH = SCRIPT[SCRIPT.index('/* P277-SWITCH-END */'):SCRIPT.index('/* P236 (owner, 13 December 2026)')]


def node(code):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'probe.js'
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr[:1500])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class SwitchModel(unittest.TestCase):
    def run_steps(self, steps):
        code = SWITCH_MODEL + r"""
const m=appSwitchModel(),out=[];m.known(['mail','chat','drive','erpnext','dms']);
for(const [what,...args] of STEPS){const r=m[what](...args);out.push({r:r===undefined?null:r,open:m.open,list:m.list()});}
console.log(JSON.stringify(out));""".replace('STEPS', json.dumps(steps))
        return node(code)

    def test_a_quick_alt_tab_swaps_the_two_most_recent(self):
        out = self.run_steps([['used', 'drive'], ['used', 'mail'], ['step', False, 'mail'], ['done'],
                              ['used', 'drive'], ['step', False, 'drive'], ['done']])
        self.assertEqual(out[1]['list'][:2], ['mail', 'drive'])
        self.assertEqual(out[3]['r'], 'drive')
        self.assertIsNone(out[3]['open'])
        self.assertEqual(out[6]['r'], 'mail')

    def test_tab_steps_on_shift_tab_steps_back_round_the_ends(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['step', False, 'drive'],
                              ['step', True, 'drive'], ['step', True, 'drive'], ['step', True, 'drive'], ['done']])
        self.assertEqual(out[1]['open']['list'], ['drive', 'mail', 'chat', 'erpnext', 'dms'])
        self.assertEqual([o['open']['at'] for o in out[1:6]], [1, 2, 1, 0, 4])
        self.assertEqual(out[6]['r'], 'dms')

    def test_shift_tab_first_picks_the_least_recent(self):
        out = self.run_steps([['used', 'drive'], ['step', True, 'drive'], ['done']])
        self.assertEqual(out[2]['r'], 'dms')

    def test_from_home_the_first_tab_picks_the_most_recent(self):
        out = self.run_steps([['used', 'chat'], ['step', False, ''], ['done']])
        self.assertEqual(out[2]['r'], 'chat')

    def test_escape_closes_without_switching(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['cancel'], ['done']])
        self.assertIsNone(out[2]['open'])
        self.assertEqual(out[3]['r'], '')

    def test_a_click_on_an_application_in_the_strip(self):
        out = self.run_steps([['used', 'drive'], ['step', False, 'drive'], ['pick', 3], ['done']])
        self.assertEqual(out[3]['r'], 'erpnext')

    def test_nothing_to_switch_to(self):
        code = SWITCH_MODEL + "const m=appSwitchModel();m.known(['drive']);m.used('drive');" \
                              "console.log(JSON.stringify([m.step(false,'drive'),m.open]));"
        self.assertEqual(node(code), [False, None])

    def test_the_calculator_never_opened_comes_after_the_applications(self):
        # owner, 24 December 2026: in the strip also before it was first opened, after the other apps; picked, it
        # leads the list; still there after it was closed (the Desk keeps listing it)
        code = SWITCH_MODEL + r"""
const m=appSwitchModel();m.known(['mail','chat','drive','calc']);m.used('drive');m.step(false,'drive');
const first=m.open.list;m.pick(first.indexOf('calc'));const picked=m.done();m.used('calc');
m.known(['mail','chat','drive','calc']);m.used('mail');console.log(JSON.stringify([first,picked,m.list()]));"""
        first, picked, after = node(code)
        self.assertEqual(first, ['drive', 'mail', 'chat', 'calc'])
        self.assertEqual(picked, 'calc')
        self.assertEqual(after, ['mail', 'calc', 'drive', 'chat'])

    def test_applications_no_longer_offered_leave_the_list(self):
        out = self.run_steps([['used', 'drive'], ['known', ['drive', 'mail']]])
        self.assertEqual(out[1]['list'], ['drive', 'mail'])


class SwitchGlue(unittest.TestCase):
    def test_thin_clients_only(self):   # and the Windows client (P198, tests/test_desk_windows_client.py)
        self.assertIn('if(keyClient){\nconst switcher=appSwitchModel()', SWITCH)
        self.assertIn('const keyClient=thinClient||!!window.desktopClient;window.__cloudDeskKeys=keyClient;', SCRIPT)
        self.assertLess(SCRIPT.index('const thinClient=(()=>{'), SCRIPT.index('/* P277-SWITCH-BEGIN */'))

    def test_keys_on_the_desk(self):
        self.assertIn("document.addEventListener('keydown',e=>{const k=deskKey(e);if(k){e.preventDefault();e.stopPropagation();deskKeys.press(k,'page');return;}", SWITCH)
        self.assertIn("if(switcher.open&&e.key==='Escape')", SWITCH)
        self.assertIn("document.addEventListener('keyup',e=>{if(e.key==='Control')upAt=Date.now();if(switcher.open&&(e.key==='Control'||!e.ctrlKey)){e.preventDefault();finishSwitch();}},true);", SWITCH)
        self.assertIn("document.addEventListener('pointermove',e=>{if(switcher.open&&!e.ctrlKey&&idle)finishSwitch();},true);", SWITCH)
        # a quick press swaps without the strip flashing up
        self.assertIn('later=setTimeout(paintSwitch,150);', SWITCH)

    def test_alt_tab_no_longer_opens_the_strip(self):
        self.assertNotRegex(SWITCH, r"e\.key==='Tab'&&e\.altKey")
        self.assertNotIn("e.key==='Alt'", SWITCH)
        self.assertNotIn("!e.altKey&&idle", SWITCH)

    def test_keys_from_the_frames_only_from_a_window_inside_the_desks_frames(self):
        # only the names we know; Ctrl+Tab in the older form (a page not yet updated) means the tabs now
        self.assertIn("if(!typed&&!['app-next','app-previous','tab-next','tab-previous','commands','home','ctrl-up'].includes(key))return;", SWITCH)
        self.assertIn("d.type==='app-switch'&&d.key==='ctrl-tab'?'tab-next'", SWITCH)
        self.assertIn("const ours=[...frames.values(),...openFileFrames()].map(f=>f.contentWindow);", SWITCH)
        # a letter on its way to the command box counts from the same windows only, and only while the box is open
        self.assertIn("if(!found)return;if(typed){if($('ph-commands').open){", SWITCH)
        self.assertIn("return;}if(key==='ctrl-up')deskKeys.up();else deskKeys.press(key,'page');", SWITCH)

    def test_the_strip_names_and_icons_as_text_and_copies(self):
        self.assertIn("const nameOf=id=>id==='web'?'Web':id==='calc'?'Calculator':id==='user'?'User':(manifest.get(id)?.name||id);", SWITCH)
        self.assertIn("name.textContent=nameOf(id);", SWITCH)
        self.assertIn("b.setAttribute('aria-selected',String(i===st.at));", SWITCH)
        self.assertIn('return own.cloneNode(true);', SWITCH)
        self.assertNotIn('innerHTML', SWITCH)
        self.assertIn('<div id="ph-switcher" role="listbox" aria-label="Applications" hidden></div>', PAGE)
        self.assertIn('#ph-switcher{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);', PAGE)

    def test_the_most_recent_follows_the_desks_one_show(self):
        self.assertIn("appShown.push(id=>{current=manifest.has(id)?id:'';switcher.used(current);});", SWITCH)
        self.assertIn("const back=afterWeb;afterWeb=false;if(back||id!==front())show(id);focusFront();}", SWITCH)

    def test_every_application_in_a_frame_passes_the_keys_on(self):
        msg = 'cloud-desk-keys'
        for path in ('integrations/drive/workspace.js', 'integrations/chat/web-module/index.js',
                     'integrations/mail/overlay/components/cloud-session-guard.tsx',
                     'integrations/dms/cloud_session/session.js', 'erpnext_drive_integrations/public/session.js',
                     'integrations/onlyoffice/editor-wopi.ejs'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn(msg, text, path)
            # the keys (the same text everywhere, tests/test_desk_keys.py) and the release of Ctrl; Alt+Tab is not taken
            self.assertIn("'ctrl-up'", text, path)
            self.assertNotIn("'ctrl-tab'", text, path)
            self.assertNotIn("'alt-up'", text, path)
            self.assertIn('/* DESK-KEYS-BEGIN */', text, path)
            self.assertNotRegex(text, r"e(vent)?\.key ?=== ?'Tab' ?&& ?e(vent)?\.altKey", path)
            self.assertRegex(text, r"e(vent)?\.key ?=== ?'Control'", path)


class WebInTheSwitcher(unittest.TestCase):
    """The Web window (P219) in the switcher, matching the thin client's image of 20 December 2026: listed while its
    window is open (/web/status "open"); chosen, it is shown as the "Web" button does (POST /web/show {top}); Alt+Tab in
    the Web window hides it and raises /web/status "switched", and the Desk opens the strip with Web the most recent."""

    WEB = SCRIPT[SCRIPT.index('/* P219 (owner, 10 December 2026): the Web app on a thin client.'):]

    def test_listed_while_its_window_is_open(self):
        self.assertIn("const ids=()=>[...apps.map(a=>a.id).filter(id=>manifest.has(id)),...(webOpen()||webFront()?['web']:[]),...(calcForSwitch.listed&&calcForSwitch.listed()?['calc']:[]),'user'];", SWITCH)
        self.assertIn("if(typeof webForSwitch==='object')Object.assign(webForSwitch,{open:()=>state.open,front:()=>current,show:()=>void openWeb(''),leave:()=>{current=false;sent=false;mark(false);}});", self.WEB)

    def test_chosen_it_shows_as_the_web_button_does(self):
        self.assertIn("if(id==='web'){afterWeb=false;if(calcForSwitch.hide)calcForSwitch.hide();if(!webFront()&&webForSwitch.show)webForSwitch.show();return;}", SWITCH)
        self.assertIn("async function openWeb(site){const was=sent,my=++turn;current=true;mark(true);closePops();if(typeof webForSwitch==='object')webForSwitch.shown?.();sent=true;openedAt=Date.now();if(helpCover.on()){await helpCover.covered();/* the person went on meanwhile */if(!current||!sent||covered())return;}try{await post('/web/show'", self.WEB)

    def test_alt_tab_in_the_web_window_counted_by_the_thin_client(self):
        self.assertIn("if(Number.isInteger(s?.switched)){if(switched!==null&&s.switched>switched){const was=current;current=false;sent=false;mark(false);if(was||state.open)webForSwitch.cameBack?.();}switched=s.switched;}".replace("webForSwitch.cameBack", "if(typeof webForSwitch==='object')webForSwitch.cameBack"), self.WEB)
        # the status is read again whenever the Desk gets the focus back
        self.assertIn("addEventListener('focus',()=>void tick(true));", self.WEB)
        self.assertIn("webForSwitch.cameBack=()=>{if(switcher.open)return;switcher.used('web');afterWeb=true;known();if(!switcher.step(false,'web'))return;paintSwitch();idle=setTimeout(finishSwitch,3000);};", SWITCH)

    def test_a_key_reaching_the_desk_while_web_was_in_front(self):
        self.assertIn("function fromWeb(){if(!webFront())return false;if(webForSwitch.leave)webForSwitch.leave();switcher.used('web');afterWeb=true;return true;}", SWITCH)
        self.assertIn("const came=fromWeb(),at=came?'web':front();", SWITCH)
        self.assertIn("if(!switcher.step(back,at))return;", SWITCH)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_web_the_most_recent_letting_go_lands_on_the_app_before_it(self):
        code = SWITCH_MODEL + """const m=appSwitchModel();m.known(['mail','drive','web']);m.used('drive');m.used('web');
m.step(false,'web');const a=m.done();console.log(JSON.stringify([a]));"""
        self.assertEqual(node(code), ['drive'])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ThinClientLine(unittest.TestCase):
    """The values come from the thin client's consent extension as window.thinclientInfo = {tc_desk, tc_version} and the
    event "thinclient-info" (the image of 20 December 2026), the same route as P219's token."""

    def line(self, info):
        code = SCRIPT[SCRIPT.index('function tcLine('):]
        code = code[:code.index('\n')] + f"\nconsole.log(JSON.stringify(tcLine({json.dumps(info)})));"
        return node(code)

    def test_both_parts(self):
        self.assertEqual(self.line({'tc_desk': '2', 'tc_version': 'v1.13'}), 'Desk 2 · Thin client v1.13')
        self.assertEqual(self.line({'tc_desk': '3', 'tc_version': 'v1.14 test'}), 'Desk 3 · Thin client v1.14 test')

    def test_an_empty_part_is_left_out(self):
        self.assertEqual(self.line({'tc_desk': '', 'tc_version': 'v1.13'}), 'Thin client v1.13')
        self.assertEqual(self.line({'tc_desk': '2', 'tc_version': ''}), 'Desk 2 · Thin client')
        self.assertEqual(self.line(None), 'Thin client')

    def test_values_not_in_their_form_are_ignored(self):
        self.assertEqual(self.line({'tc_desk': '10', 'tc_version': '1.13'}), 'Thin client')
        self.assertEqual(self.line({'tc_desk': 2, 'tc_version': 'v1.13<b>'}), 'Thin client')

    def test_read_at_load_and_on_the_event_thin_clients_only(self):
        self.assertIn("if(thinClient){const l=$('ph-tc-line'),paintTc=()=>{if(l){l.textContent=tcLine(window.thinclientInfo);l.hidden=false;}};paintTc();addEventListener('thinclient-info',paintTc);}", SCRIPT)
        self.assertNotIn("q.get('tc_desk')", SCRIPT)   # not on the address (changed to the image's route, 20 December 2026)

    def test_the_line_is_at_the_top_of_the_menu(self):
        self.assertIn('<div id="ph-user-menu" class="ph-pop" role="menu" hidden><p class="ph-tc" id="ph-tc-line" hidden></p><p class="ph-who">', PAGE)


if __name__ == '__main__':
    unittest.main()
