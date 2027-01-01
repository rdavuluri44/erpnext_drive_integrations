"""Our module inside the chat screen (P73, P111, P53; register CHAT-8): read as text, as the browser gets it.

The module runs only inside Element Web, so these checks are static: what it hides, what it answers the Desk, that
it answers only the Desk, and that a new Element image cannot be pinned without checking the module against it.
"""
import json
import re
import subprocess
import shutil
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / 'integrations/chat/web-module/index.js').read_text(encoding='utf-8')
FILES = (ROOT / 'integrations/chat/web-module/files.js').read_text(encoding='utf-8')
BASE = json.loads((ROOT / 'integrations/chat/web-module-base.json').read_text(encoding='utf-8'))
STACK = json.loads((ROOT / 'deployment/stacks/chat.compose.json').read_text(encoding='utf-8'))


class Module(unittest.TestCase):
    def test_it_is_a_module_of_element_s_plug_in_interface(self):
        self.assertIn('export default class CloudDesk {', MODULE)
        version = re.search(r"static moduleApiVersion = '([^']+)';", MODULE).group(1)
        major = BASE['module_api'].split('.')[0]
        self.assertIn('^%s.0.0' % major, version.split(' || '), 'the interface version Element offers is accepted')
        self.assertIn('async load() {', MODULE)

    def test_a_new_element_image_needs_the_module_checked_again(self):
        self.assertEqual(STACK['services']['web']['image'], BASE['image'],
                         'the chat screen\'s image changed: check the module on the test site (CHAT-8), then update '
                         'integrations/chat/web-module-base.json')

    def test_it_answers_only_the_desk_that_frames_it(self):
        self.assertIn("const DESK = 'https://erp.example.com';", MODULE, 'filled in with the Desk\'s name at render')
        self.assertIn("event.origin !== DESK || event.source !== window.parent || !event.data || "
                      "event.data.source !== 'cloud-desk'", MODULE)
        self.assertIn("if (FRAMED) window.parent.postMessage({ source: 'cloud-session', ...message }, DESK);", MODULE,
                      'messages go to the Desk\'s own address only')
        self.assertEqual(set(re.findall(r'https?://[^\'"\s)]+', MODULE)), {'https://erp.example.com'},
                         'the module talks to nothing else')

    def test_the_key_of_attach_a_file_opens_the_file_window(self):
        # Element (1.12.36, read again in 1.12.38) lists Ctrl+Shift+U and sends `upload_file`, and nothing in it listens. Seen in the real chat screen on 29 December 2026.
        node = shutil.which('node')
        if not node:
            self.skipTest('needs Node.js')
        part = MODULE[MODULE.index('// Ctrl+Shift+U, "Attach a file"'):MODULE.index("// The Desk's mode and font size, as")]
        script = '''const assert=require('node:assert/strict');let hear,clicks=0,clip={click(){clicks++}},write={},box=null;
const window={addEventListener:(t,f,c)=>{assert.deepEqual([t,c],['keydown',true]);hear=f;}};
const document={querySelector:q=>q==='.mx_Dialog_wrapper'?box:q==='.mx_RoomView .mx_MessageComposer [contenteditable="true"]'?write:q==='.mx_RoomView .mx_MessageComposer ~ input[type="file"]'?clip:assert.fail(q)};
''' + part + '''
const press=(o={})=>{clicks=0;let stopped=0;hear({code:'KeyU',shiftKey:true,ctrlKey:true,metaKey:false,altKey:false,repeat:false,preventDefault(){stopped++},stopImmediatePropagation(){},...o});return [clicks,stopped];};
assert.deepEqual(press(),[1,1]);assert.deepEqual(press({ctrlKey:false,metaKey:true}),[1,1]);assert.deepEqual(press({repeat:true}),[0,1]);
for(const o of[{shiftKey:false},{altKey:true},{ctrlKey:false},{code:'KeyI'}])assert.deepEqual(press(o),[0,0]);
box={};assert.deepEqual(press(),[0,1]);box=null;write=null;assert.deepEqual(press(),[0,1],'the person may not write there');
clip=null;assert.deepEqual(press(),[0,1],'no room open');'''
        done = subprocess.run([node, '-e', script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])

    def test_the_desk_s_messages(self):
        for kind in ("data.type === 'look'", "data.type === 'unsaved?'", "data.type === 'signout'"):
            self.assertIn(kind, MODULE)
        self.assertNotIn("data.type === 'find'", MODULE, 'the Desk has no search box any more (owner, 30 November 2026)')
        for reply in ("type: 'ready', signedIn: false", "type: 'ready', signedIn: true",
                      "type: 'unsaved', value: draft", "type: 'logout'"):
            self.assertIn(reply, MODULE)
        # the mode and size are Element's own settings on this device, never a page zoom
        # Element's older name for the size (baseFontSizeV2) is gone: setting it did nothing, and nobody was told.
        self.assertIn("store.setValue('fontSizeDelta', null, 'device', Math.round(16 * font) - 16)", MODULE)
        self.assertNotIn('baseFontSize', MODULE)
        self.assertIn("store.setValue('use_system_theme', null, 'device', true)", MODULE)
        self.assertNotIn('zoom', MODULE)

    def test_the_desk_s_tabs(self):
        """P369. Run in the real Element by integrations/chat/tabs-test/trial.py."""
        for word in ("data.type === 'tabs?'", "data.type === 'tab'", "type: 'tabs', ready, round: tab.round, current:"):
            self.assertIn(word, MODULE)
        self.assertEqual(MODULE.count('PEOPLE_IN_PROJECTS'), 2, 'the place of People and Other rooms is one constant')
        self.assertIn('setTimeout(() => tellTabs(true), 1000)', MODULE, 'at most once a second')
        shown = MODULE[MODULE.index('function tabsNow()'):MODULE.index('function tellTabs(')]
        for private in ('getSender', 'getUserId())', 'getContent', 'lastMessage', 'timeline'):
            self.assertNotIn(private, shown.replace('cli.getUserId()', ''), 'names and counts of the own rooms, nothing else')

    def test_element_s_own_search_is_back(self):
        # owner, 30 November 2026: "put back the apps's one search"
        self.assertIn("pane.replaceChildren(searchButton(), ...sections);", MODULE)
        self.assertIn("new KeyboardEvent('keydown', { key: 'k', code: 'KeyK'", MODULE, 'the button opens what Ctrl+K opens')
        self.assertIn("event.key === ',')", MODULE, 'only Ctrl+, (settings) is stopped')
        hidden = re.search(r'const STYLE = `\n(.*?)\{display:none!important\}', MODULE, re.S).group(1)
        for shown in ('.mx_SpotlightDialog_wrapper', '.mx_RoomSummaryCard_search'):
            self.assertNotIn(shown, hidden, shown)

    def test_one_left_pane_and_nothing_people_should_not_use(self):
        hidden = re.search(r'const STYLE = `\n(.*?)\{display:none!important\}', MODULE, re.S).group(1)
        for selector in ('.mx_SpacePanel', '.mx_LeftPanel_roomListContainer>:not(#uf-chat-pane)', '.mx_ToastContainer:not(:has(.mx_IncomingCallToast))',
                         '.mx_HomePage_default_buttons', '.mx_UserSettingsDialog', '.mx_SpaceCreateMenu_wrapper'):
            self.assertIn(selector, hidden)
        self.assertIn("'.mx_UserSettingsDialog,.mx_CreateRoomDialog,.mx_SpaceCreateMenu'", MODULE)
        for heading in ("'People'", "'Other rooms'"):
            self.assertIn(heading, MODULE)

    def test_only_the_call_window_of_element_s_pop_ups_is_seen(self):
        """Owner, 31 December 2026. Seen by a person: integrations/chat/call-test/two_people.py and tabs-test/trial.py."""
        hidden = re.search(r'const STYLE = `\n(.*?)\{display:none!important\}', MODULE, re.S).group(1).replace('\n', '').split(',')
        self.assertNotIn('.mx_ToastContainer', hidden, 'the call window is in there')
        for part in ('.mx_ToastContainer:not(:has(.mx_IncomingCallToast))', '.mx_ToastContainer_stacked::before', '.mx_IncomingCallToast_expandButton',
                     '.mx_IncomingCallToast_AvatarWithDetails>:last-child>:last-child'):
            self.assertIn(part, hidden)
        for stays in ('.mx_IncomingCallToast_buttons', '.mx_IncomingCallToast_actionButton'):
            self.assertFalse([part for part in hidden if stays in part], stays)
        self.assertIn("if (cameraSeen.has(box)) continue;", MODULE, 'pressed once: what the person chooses afterwards stays')
        self.assertIn("if (box.checked) box.click();", MODULE)

    def test_the_page_does_not_take_the_keyboard_in_the_desk(self):
        """Chat may be hidden there. In the real page: call-test/two_people.py, section 8."""
        self.assertIn('if (FRAMED) window.focus = () => undefined;', MODULE)

    def test_a_ring_does_not_outlive_its_call(self):
        """Element starts the ring of a call missed before the first click together with the next call's. In the real page: call-test/two_people.py, section 8."""
        self.assertIn("if (!ringWanted()) quiet(this);", MODULE)
        self.assertIn("if (ring && !ringWanted()) quiet(ring);", MODULE)
        self.assertIn("if (!this.loop) return;", MODULE, 'every other sound is left alone')

    def test_a_call_is_told_to_the_desk_and_answered_for_it(self):
        """Owner, 31 December 2026. In the real Element: integrations/chat/tabs-test/trial.py and call-test/two_people.py."""
        for word in ("type: 'call', id, room: room.roomId, name, direct,", "tell({ type: 'call-end', id })", "data.type === 'call-join' && typeof data.id === 'string'",
                     "data.type === 'call-decline' && typeof data.id === 'string'"):
            self.assertIn(word, MODULE)
        join = MODULE[MODULE.index('function joinCall(id)'):MODULE.index('function declineCall(id)')]
        self.assertIn('voiceOnly: true', join, 'the camera stays off until the person switches it on in the call')
        self.assertIn('if (!call || !window.mxDispatcher) return;', join, 'an unknown id does nothing')

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_which_call_is_told(self):
        """A missed call and the call that rings, in one room; and a page that starts with windows for calls that are over."""
        code = MODULE[MODULE.index("const CALL = 'org.matrix"):MODULE.index("/** Join in the Desk's box")]
        script = """
const FRAMED = true, told = [], now = Date.now(); let toasts = [], people = [], events = [];
const tell = (m) => { told.push(m.type + ' ' + m.id); if (m.name) names.push(m.name); }, chatName = (n) => n.slice(1).split(':')[0], setInterval = () => 1, clearInterval = () => {};
const event = (id, ago) => ({ getId: () => id, getRoomId: () => '!a', getType: () => 'org.matrix.msc4075.rtc.notification', getSender: () => '@ravi:x',
    getTs: () => now - ago, getContent: () => ({ sender_ts: now - ago, lifetime: 60000, notification_type: 'ring' }) });
const toast = (e) => ({ key: 'call__!a', priority: 100, props: { notificationEvent: e } });      // Element's key names the room, not the call
let called = 'Ravi', chats = {}, shown = false; const names = [], document = { querySelector: () => shown };
const room = { roomId: '!a', name: 'Accounts', getLiveTimeline: () => ({ getEvents: () => events }), getMember: (id) => called && id === '@ravi:x' ? { name: called + ' (@ravi:x)', rawDisplayName: called } : null };
const cli = { getUserId: () => '@me', getRoom: () => room, getRooms: () => [room], getDeviceId: () => 'HERE', getAccountData: () => ({ getContent: () => chats }), getPushActionsForEvent: () => ({ notify: true }),
    matrixRTC: { getRoomSession: () => ({ memberships: people.map((userId) => ({ userId, deviceId: userId === '@me' ? 'HERE' : 'THERE' })) }) } };
const client = () => cli, window = { mxToastStore: { getToasts: () => toasts } };
""" + code + """
const step = (name, on) => { told.length = 0; on(); out[name] = [...told]; }, out = {};
const missed = event('$missed', 20000), rings = event('$rings', 1000), next = event('$next', 0);
step('a window while the page starts', () => { people = ['@ravi:x']; toasts = [toast(missed)]; lookAtCalls(); });
step('over by the look', () => { people = []; events = [missed]; earlierCalls(cli); });
step('its window is still there', () => { lookAtCalls(); });
step('a new call', () => { people = ['@ravi:x']; toasts = [toast(rings)]; events = [missed, rings]; lookAtCalls(); });
step('looked for again', () => { earlierCalls(cli); });
step('called again at once', () => { toasts = [toast(next)]; lookAtCalls(); });
step('over', () => { people = []; lookAtCalls(); });
step('not told twice', () => { people = ['@ravi:x']; lookAtCalls(); });
// the name in the box, and a call that was told after the page was loaded again
const more = (name, on) => { names.length = 0; step(name, on); out[name] = [...names]; };
let n = 0; const again = () => { people = ['@ravi:x']; toasts = [toast(event('$more' + n++, 0))]; lookAtCalls(); };
more('a room', again);
chats = { '@ravi:x': ['!a'] };
more('between two people', again);
called = '@ravi:x'; more('without a name', again);
called = ''; more('not known in the chat', again);
// Element's own window
const text = { nodeValue: 'Accounts' }; let person; shown = { firstChild: text, closest: () => ({ toggleAttribute: (name, on) => { person = on; } }) };
nameTheCaller(); out['the window, between two people'] = [text.nodeValue, person];
text.nodeValue = 'Another name'; lookAtCalls(); out['another name while it rings'] = text.nodeValue;
chats = {}; text.nodeValue = 'Accounts'; nameTheCaller(); out['the window, a room'] = [text.nodeValue, person];
chats = { '@ravi:x': ['!a'] }; shown = false;
toasts = []; people = []; lookAtCalls();
const late = event('$late', 0); let elsewhere = [];
cli.getRooms = () => [room, { roomId: '!b', getLiveTimeline: () => ({ getEvents: () => [] }) }];
cli.matrixRTC.getRoomSession = (one) => ({ memberships: one.roomId === '!b' ? elsewhere : people.map((userId) => ({ userId })) });
step('told after a reload', () => { people = ['@ravi:x']; events = [late]; earlierCalls(cli); });
step('then in another call', () => { shown = true; elsewhere = [{ userId: '@me', deviceId: 'HERE' }]; lookAtCalls(); });
console.log(JSON.stringify(out));
"""
        done = subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            'a window while the page starts': [], 'over by the look': [], 'its window is still there': [], 'a new call': ['call $rings'], 'looked for again': [],
            'called again at once': ['call-end $rings', 'call $next'], 'over': ['call-end $next'], 'not told twice': [],
            'a room': ['Accounts'], 'between two people': ['Ravi'], 'without a name': ['ravi'], 'not known in the chat': ['ravi'],
            'the window, between two people': ['ravi', True], 'the window, a room': ['Accounts', False], 'another name while it rings': 'ravi',
            'told after a reload': ['call $late'], 'then in another call': ['call-end $late']})

    def test_the_sign_in_page_is_plain_not_a_photo(self):
        # owner, 30 November 2026: "make this white background" (P129)
        self.assertIn('.mx_AuthPage{background:var(--cpd-color-bg-canvas-default)!important}', MODULE,
                      'the page colour beats the photo Element sets inline; white in light mode')
        self.assertIn('.mx_AuthPage_modalBlur{display:none!important}', MODULE, 'no blurred copy of the photo')
        self.assertIn('.mx_AuthFooter{background:none!important;opacity:1}', MODULE, 'no dark band at the bottom')
        self.assertIn('.mx_AuthFooter a:link,.mx_AuthFooter a:visited,.mx_AuthFooter a:hover'
                      '{color:var(--cpd-color-text-secondary)!important}', MODULE, 'the footer stays readable')
        config = json.loads((ROOT / 'integrations/chat/element-config.json').read_text(encoding='utf-8'))
        self.assertEqual(config['branding'], {'auth_footer_links': []},
                         "no Blog, Mastodon or GitHub links; Element keeps its own \"Powered by Matrix\"")

    def test_the_identity_step_after_a_new_sign_in_is_finished(self):
        # P139, owner, 1 December 2026: "chat error"; no room is encrypted, so the step protects nothing
        self.assertIn("const finish = window.matrixChat && window.matrixChat.onCompleteSecurityE2eSetupFinished;", MODULE)
        self.assertIn("document.querySelector('.mx_CompleteSecurity_header')", MODULE)
        self.assertIn('.mx_AuthPage:has(.mx_CompleteSecurity_header){visibility:hidden!important}', MODULE)
        config = json.loads((ROOT / 'integrations/chat/element-config.json').read_text(encoding='utf-8'))
        self.assertFalse(config['force_verification'], 'only then is the step one that may be finished')

    def test_the_message_box_does_not_speak_of_encryption(self):
        words = json.loads((ROOT / 'integrations/chat/web-module/translations.json').read_text(encoding='utf-8'))
        self.assertEqual(set(words), {'composer|placeholder', 'composer|placeholder_reply', 'composer|placeholder_thread'})
        for text in words.values():
            self.assertNotIn('encrypt', text['en'])
        self.assertEqual(words['composer|placeholder'], {'en': 'Send a message…'})


class Hidden(unittest.TestCase):
    """P369: the Desk hides Chat's frame while another application is in front; new messages count on the icon all the same."""

    def test_a_new_message_is_told_from_a_hidden_frame(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest('needs Playwright')
        chat = """<div class="mx_LeftPanel_roomListContainer"></div><script type="module">
            window.heard = {}; window.n = 0;
            const room = {roomId: '!a:t', name: 'Plan', getMyMembership: () => 'join', isSpaceRoom: () => false,
                getUnreadNotificationCount: (kind) => kind === 'total' ? window.n : 0};
            const cli = {getUserId: () => '@a:t', isInitialSyncComplete: () => true, getRooms: () => [room], getRoom: () => null,
                getAccountData: () => null, on: (name, run) => { window.heard[name] = run; }};
            window.mxMatrixClientPeg = {get: () => cli};
            const {default: Module} = await import('/module.js');
            await new Module({}).load();
            document.body.append('started');</script>"""
        desk = """<iframe style="display:none" src="https://chat.example.com/"></iframe><script>window.told = [];
            addEventListener('message', (event) => { if (event.data.type === 'tabs') told.push(event.data.rooms.map((room) => room.unread).join()); });</script>"""
        pages = {'https://erp.example.com/': ('text/html', desk), 'https://chat.example.com/': ('text/html', chat),
                 'https://chat.example.com/module.js': ('text/javascript', MODULE),
                 'https://chat.example.com/files.js': ('text/javascript', FILES)}

        def answer(route):
            kind, body = pages.get(route.request.url, ('text/plain', ''))
            route.fulfill(status=200, content_type=kind, body=body)

        with sync_playwright() as play:
            try:
                browser = play.chromium.launch(channel='chrome')
            except Exception:
                self.skipTest('needs Chrome')
            try:
                page = browser.new_page()
                page.route('**/*', answer)
                page.goto('https://erp.example.com/')
                frame = next(one for one in page.frames if 'chat.' in one.url)
                frame.wait_for_function("!!window.heard['Room.timeline']", polling=50)     # a hidden page has no animation frames
                page.evaluate("frames[0].postMessage({source: 'cloud-desk', type: 'tabs?'}, '*')")
                page.wait_for_function("told.join('|') === '0'", timeout=5000)
                frame.evaluate("window.n = 3; window.heard['Room.timeline']()")
                page.wait_for_function("told.join('|') === '0|3'", timeout=5000)
                for _ in range(5):      # nothing new in the list: nothing is told
                    frame.evaluate("window.heard['Room.timeline']()")
                page.wait_for_timeout(1500)
                self.assertEqual(page.evaluate('told'), ['0', '3'])
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
