"""P198, third build (owner, 25 December 2026): the Desk's keys, the person's menu, the command box and links in the running
Desk, the same on a thin client and in the Windows client (integrations/desktop-client/CONTRACT.md, sections 9 and 10).

| Keys | What they do |
| Ctrl + the key above Tab (Shift: back) | the applications in rotation; "User", the person's menu, is one of the stops |
| Ctrl+Tab (Shift: back) | the tabs of the application in front |
| Alt+Space | the command box |
| Alt+Home | the Desk's Home |
| F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N, Alt+F4 | nothing |
| Ctrl+PageUp/PageDown, Alt+PageUp/PageDown | not ours |

A plain browser keeps all its own keys. `InNode` runs everywhere, `InABrowser` needs Playwright and Chrome (headless).
Written with AI assistance.
"""
import json
import re
import unittest
from pathlib import Path

from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = wc.SCRIPT
BEGIN, END = '/* DESK-KEYS-BEGIN */', '/* DESK-KEYS-END */'
PAGES = ('erpnext_drive_integrations/public/session.js', 'integrations/chat/web-module/index.js',
         'integrations/dms/cloud_session/session.js', 'integrations/drive/workspace.js',
         'integrations/mail/overlay/components/cloud-session-guard.tsx', 'integrations/onlyoffice/editor-wopi.ejs')
ORIGIN = 'https://erp.example.com'
APPS = [{'id': 'erpnext', 'url': '/desk/setup/home?uf_entry=erpnext'}, {'id': 'hrms', 'url': '/desk/hr-setup'},
        {'id': 'insights', 'url': '/insights'}, {'id': 'drive', 'url': 'https://drive.example.com/files/spaces/projects'},
        {'id': 'admin', 'url': '/admin-board', 'tabs': [{'url': '/admin-board'}, {'url': '/admin-alerts'}]}]


def part(name):
    return SCRIPT[SCRIPT.index('/* P198-%s-BEGIN */' % name):SCRIPT.index('/* P198-%s-END */' % name)]


def keys_of(text):
    text = text[text.index(BEGIN):text.index(END)]
    return re.sub(r'\s+', ' ', text.replace('(e: KeyboardEvent): string {', '(e){'))


@unittest.skipUnless(wc.shutil.which('node'), 'needs node')
class InNode(unittest.TestCase):
    def test_every_page_of_the_desk_has_the_same_keys(self):
        wanted = keys_of(SCRIPT)
        for name in PAGES:
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertEqual(text.count(BEGIN), 1, name)
            self.assertEqual(keys_of(text), wanted, name)
            for old in ("'ctrl-tab'", 'cloud-editor-keys', "'PageUp'"):
                self.assertNotIn(old, text, name)

    def test_the_keys(self):
        ev = lambda key, code='', **mods: {'key': key, 'code': code, **{m + 'Key': True for m in mods}}
        table = [
            (ev('`', 'Backquote', ctrl=1), 'app-next'), (ev('~', 'Backquote', ctrl=1, shift=1), 'app-previous'),
            (ev('²', 'Backquote', ctrl=1), 'app-next'), (ev('`', 'Quote', ctrl=1), ''),       # by its place, not its letter
            (ev('Tab', 'Tab', ctrl=1), 'tab-next'), (ev('Tab', 'Tab', ctrl=1, shift=1), 'tab-previous'),
            (ev('Tab', 'Tab', shift=1), ''), (ev('Tab', 'Tab', alt=1), ''), (ev('Tab', 'Tab'), ''),
            (ev(' ', 'Space', alt=1), 'commands'), (ev(' ', 'Space', ctrl=1, shift=1), ''), (ev(' ', 'Space'), ''),
            (ev('Home', 'Home', alt=1), 'home'), (ev('Home', 'Home'), ''), (ev('Home', 'Home', ctrl=1), ''),
            (ev('F5', 'F5'), 'none'), (ev('F5', 'F5', ctrl=1), 'none'), (ev('r', 'KeyR', ctrl=1), 'none'),
            (ev('R', 'KeyR', ctrl=1, shift=1), 'none'), (ev('к', 'KeyR', ctrl=1), 'none'), (ev('p', 'KeyR', ctrl=1), ''),
            (ev('n', 'KeyN', ctrl=1), 'none'), (ev('F4', 'F4', alt=1), 'none'), (ev('F4', 'F4'), ''),
            (ev('PageUp', 'PageUp', ctrl=1), ''), (ev('PageDown', 'PageDown', alt=1), ''), (ev('r', 'KeyR'), ''),
            (ev('`', 'Backquote', ctrl=1, alt=1), ''), (ev('Tab', 'Tab', ctrl=1, meta=1), ''), ({}, '')]
        out = wc.node(keys_of(SCRIPT) + 'console.log(JSON.stringify(%s.map(deskKey)));' % json.dumps([t[0] for t in table]))
        self.assertEqual(out, [t[1] for t in table])

    def test_one_press_counts_once(self):
        out = wc.node(part('GATE') + """let t=0;const g=keyGate(()=>t),out=[];
for(const [at,name,from] of [[0,'tab-next','app'],[5,'tab-next','page'],[35,'tab-next','app'],[40,'tab-next','page'],
 [50,'home','page'],[900,'tab-next','page'],[905,'tab-next','app']]){t=at;out.push(g(name,from));}console.log(JSON.stringify(out));""")
        self.assertEqual(out, [True, False, True, False, True, True, False])

    def test_the_rule_for_addresses(self):
        yes = [
            ({'path': '/desk/task/TASK-1?x=1'}, ['erpnext', '/desk/task/TASK-1?x=1']),
            ({'path': '/insights/dashboard/a'}, ['insights', '/insights/dashboard/a']),
            ({'path': '/#open:/desk/task'}, ['erpnext', '/desk/task']),
            ({'path': '/place_holder?open=%2Fdesk%2Ftask'}, ['erpnext', '/desk/task']),
            ({'path': '/#drive:/files/spaces/a%20b'}, ['drive', '/files/spaces/a%20b']),
            ({'path': '/#hrms'}, ['hrms', '']),
            ({'path': '/#admin:/admin-alerts'}, ['admin', '/admin-alerts']),
            ({'site': 'drive', 'path': '/f/123'}, ['drive', '/f/123']),
            ({'site': 'hrms', 'path': '/desk/employee'}, ['hrms', '/desk/employee']),
            ({'site': 'admin', 'path': '/admin-board'}, ['admin', '/admin-board'])]
        no = [{'path': p} for p in (
            '/api/method/x', '/desk/../api/method/x', '/desk/%2e%2e/api/method/x', '//evil.example/desk/', 'https://evil.example/desk/',
            '/\\evil.example/desk/', '/desk', '/desk/a b', 'javascript:alert(1)', '/#open:/api/method/x', '/#open:https://evil.example/',
            '/#erpnext:/api/method/x', '/?open=//evil.example', '/insightsx', '/login', '', None, 5)] + [
            {'site': 'drive', 'path': '//evil.example/x'}, {'site': 'drive', 'path': 'https://evil.example/'},
            {'site': 'mail', 'path': '/mail/'}, {'site': 'erpnext', 'path': '/api/method/x'},
            {'site': 'admin', 'path': '/files/secret'}, {}, None]
        out = wc.node(part('LINK').replace('let pendingOpen', '//') +
                      'const a=%s;console.log(JSON.stringify(%s.map(d=>{const l=deskLink(d,a,%s);return l&&[l.id,l.path];})));'
                      % (json.dumps(APPS), json.dumps([y[0] for y in yes] + no), json.dumps(ORIGIN)))
        self.assertEqual(out[:len(yes)], [y[1] for y in yes])
        self.assertEqual([n for n, found in zip(no, out[len(yes):]) if found], [])

    def test_what_is_typed(self):
        names = ['ERP', 'Drive', 'Mail', 'Chat', 'Thin clients', 'Lock', 'Sign out', 'Switch off', 'Light mode', 'Dark mode', 'Café list']
        out = wc.node(part('COMMANDS') + 'const l=%s.map(name=>({name}));console.log(JSON.stringify(["","s","li","mode da","off","cafe","zz"]'
                      '.map(t=>commandMatches(l,t).map(c=>c.name))));' % json.dumps(names))
        self.assertEqual(out[0], names)
        self.assertEqual(out[1][:2], ['Sign out', 'Switch off'])
        self.assertEqual(out[2][:3], ['Light mode', 'Café list', 'Thin clients'][:1] + out[2][1:3])
        self.assertEqual(out[3:], [['Dark mode'], ['Switch off'], ['Café list'], []])


# A page of the business system with the real shared script; DIRTY: a form with unsaved work.
ERP_PAGE = ('<!doctype html><title>erp</title><input id="f"><script>window.LOADED=Math.random();window.frappe={app:{},session:'
            "{user:'a'},router:{route(){}}};window.ROUTED=[];addEventListener('popstate',()=>ROUTED.push(location.pathname));"
            'window.cur_frm={is_dirty:()=>window.DIRTY===true};</script><script>' + wc.SESSION.replace('</script', '<\\/script') + '</script>')
ADMIN = {'id': 'admin', 'name': 'Admin', 'url': '/admin-board', 'logo': 'x', 'tabs': [
    {'id': 'admin', 'name': 'Admin', 'url': '/admin-board'}, {'id': 'alerts', 'name': 'Alerts', 'url': '/admin-alerts'},
    {'id': 'devices', 'name': 'Devices', 'url': '/private-network'}]}
THIN = "if(window.top===window){window.SENT=[];addEventListener('message',e=>{const d=e.data,k=/^thinclient-(lock|switch-off)-ask$/.exec(d&&d.type);if(e.source===window&&d&&(d.source==='desk'||k)){SENT.push(d);const a=k&&(window.ANSWERS||{})[k[1]];if(a)postMessage({type:'thinclient-'+k[1],id:d.id,...a},location.origin);}});}"
CAN = "window.thinclientInfo={tc_desk:'',tc_version:'v1.20',can:['lock','switch-off','keys-1225']};dispatchEvent(new Event('thinclient-info'));"


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(unittest.TestCase):
    """Real key presses in the whole page, headless; every request is answered in the test."""
    setUpClass = classmethod(wc.InABrowser.setUpClass.__func__)
    tearDownClass = classmethod(wc.InABrowser.tearDownClass.__func__)
    base = wc.InABrowser.desk
    run_on = staticmethod(wc.InABrowser.run_on)
    said = wc.InABrowser.said

    def desk(self, **over):
        over.setdefault('own', ERP_PAGE)
        over.setdefault('apps', wc.APPS + [ADMIN])
        page = self.base(**over)
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return page

    def thin(self, **over):
        page = self.desk(client=False, query='?thinclient=1', first=THIN, **over)
        page.evaluate(CAN)
        return page

    def frame(self, page, part_):
        for _ in range(100):
            found = [f for f in page.frames if f is not page.main_frame and part_ in f.url]
            if found:
                return found[0]
            page.wait_for_timeout(20)
        self.fail(part_)

    def settle(self, page, ms=1000):
        page.wait_for_timeout(30)
        self.run_on(page, ms)

    def at(self, page):
        return page.evaluate('location.hash')

    def strip(self, page):
        return page.locator('#ph-switcher button span').all_inner_texts()

    def test_applications_in_rotation_with_the_users_menu_as_a_stop(self):
        for page in (self.desk(), self.thin()):
            page.evaluate("document.querySelector('[data-status=mail]').click();document.querySelector('[data-app-id=drive]').click()")
            page.keyboard.down('Control')
            page.keyboard.press('Backquote')
            self.settle(page)
            names = self.strip(page)
            self.assertEqual((names[:2], names[-1]), (['Drive', 'Mail'], 'User'))
            self.assertEqual(page.locator('#ph-switcher [aria-selected=true]').inner_text(), 'Mail')
            box = page.locator('#ph-switcher')
            self.assertEqual(box.get_attribute('aria-activedescendant'), page.locator('#ph-switcher [aria-selected=true]').get_attribute('id'))
            page.keyboard.press('Shift+Backquote')
            page.keyboard.press('Shift+Backquote')
            self.assertEqual(page.locator('#ph-switcher [aria-selected=true]').inner_text(), 'User')
            page.keyboard.up('Control')
            self.assertEqual(self.at(page), '#drive')
            menu = page.locator('#ph-user-menu')
            self.assertTrue(menu.is_visible())
            self.assertEqual(page.evaluate('document.activeElement.id'), 'ph-about-open')
            page.keyboard.press('ArrowUp')
            self.assertIn(page.evaluate('document.activeElement.id'), ('ph-signout', 'ph-switch-off'))
            page.keyboard.press('Control+Backquote')      # from the menu: back to the application
            self.settle(page)
            self.assertFalse(menu.is_visible())
            self.assertEqual(self.at(page), '#drive')

    def test_the_keys_with_the_focus_in_an_applications_page(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        loaded = erp.evaluate('LOADED')
        erp.locator('#f').click()
        for key in ('F5', 'Control+r', 'Control+F5', 'Control+Shift+r', 'Control+n', 'Alt+F4'):
            page.keyboard.press(key)
        self.settle(page)
        self.assertEqual(erp.evaluate('LOADED'), loaded)
        self.assertEqual(self.at(page), '#erpnext')
        page.keyboard.press('Control+Backquote')
        self.settle(page)
        self.assertEqual(self.at(page), '#drive', 'from our own page')
        drive = self.frame(page, 'drive.example')
        drive.locator('#f').click()
        page.keyboard.press('Control+Backquote')
        self.settle(page)
        self.assertEqual(self.at(page), '#erpnext', "from another site's page")
        erp.locator('#f').click()
        page.keyboard.press('Alt+Space')
        self.settle(page)
        self.assertTrue(page.locator('#ph-commands').is_visible())
        self.assertEqual(page.evaluate('document.activeElement.id'), 'ph-cmd-find')
        page.keyboard.press('Escape')
        page.keyboard.press('Alt+Home')
        self.settle(page)
        self.assertEqual(self.at(page), '')

    def test_tabs_of_the_application_in_front_also_in_a_page_without_the_shared_script(self):
        page = self.desk(own=ERP_PAGE.replace(wc.SESSION.replace('</script', '<\\/script'), ''))
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        now = lambda: page.locator('#ph-filetabs [aria-selected=true]').inner_text()
        self.frame(page, '/admin-board').locator('#f').click()
        seen = []
        for key in ('Control+Tab', 'Control+Tab', 'Control+Tab', 'Control+Shift+Tab'):
            page.keyboard.press(key)
            self.settle(page)
            seen.append(now())
        self.assertEqual(seen, ['Alerts', 'Devices', 'Admin', 'Devices'])
        page.evaluate("document.querySelector('[data-app-id=drive]').click();document.querySelector('[data-app-id=admin]').click()")
        self.assertEqual(now(), 'Devices', 'the last tab stays')
        page.keyboard.press('Control+PageDown')
        page.keyboard.press('Alt+PageDown')
        self.settle(page)
        self.assertEqual(now(), 'Devices')

    def test_the_same_press_from_the_program_and_the_page_counts_once(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=admin]').click()")
        self.settle(page)
        page.locator('#ph-filetabs [aria-selected=true]').focus()
        page.evaluate("ON.key('tab-next')")
        page.keyboard.press('Control+Tab')
        self.settle(page)
        self.assertEqual(page.locator('#ph-filetabs [aria-selected=true]').inner_text(), 'Alerts')
        page.evaluate("ON.key({key:'tab-previous'});ON.key('nonsense')")
        self.assertEqual(page.locator('#ph-filetabs [aria-selected=true]').inner_text(), 'Admin')

    def test_a_quick_press_told_by_the_program_after_ctrl_was_let_go(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-status=mail]').click();document.querySelector('[data-app-id=drive]').click()")
        page.keyboard.press('Control')
        page.evaluate("ON.key('app-next')")
        self.assertEqual(self.at(page), '#mail')
        self.assertFalse(page.locator('#ph-switcher').is_visible())
        page.clock.run_for(1000)
        page.evaluate("ON.key('app-next')")
        self.run_on(page, 1000)
        self.assertTrue(page.locator('#ph-switcher').is_visible(), 'Ctrl still held')
        self.run_on(page, 5000)
        self.assertEqual(self.at(page), '#drive', 'the release was never seen')

    def test_a_plain_browser_keeps_its_own_keys(self):
        page = self.desk(client=False)
        got = page.evaluate("""['F5','Tab','Home'].map(key=>{const e=new KeyboardEvent('keydown',{key,ctrlKey:key==='Tab',altKey:key==='Home',bubbles:true,cancelable:true});
            document.dispatchEvent(e);return e.defaultPrevented;})""")
        self.assertEqual(got, [False] * 3)
        self.assertFalse(self.frame(page, 'mail.example').evaluate("(()=>{const e=new KeyboardEvent('keydown',{key:'F5',bubbles:true,cancelable:true});document.dispatchEvent(e);return e.defaultPrevented;})()"))
        page.click('#ph-user')
        rows = page.locator('#ph-user-menu .ph-row:visible').all_inner_texts()
        self.assertEqual(rows, ['About', 'Commands', 'Sign out'])
        page.click('#ph-commands-open')
        self.assertTrue(page.locator('#ph-commands').is_visible())

    def test_the_command_box_with_the_keyboard_alone(self):
        own = [{'name': 'Leave calendar', 'site': '', 'path': '/desk/leave'}, {'name': 'Elsewhere', 'site': '', 'path': '/api/method/x'}]
        page = self.desk(commands=own)
        page.keyboard.press('Alt+Space')
        names = page.locator('#ph-cmd-list [role=option] span').all_inner_texts()
        self.assertEqual(names, ['ERP', 'Drive', 'Mail', 'Chat', 'Admin', 'Alerts', 'Devices', 'Leave calendar', 'Lock', 'Sign out', 'Light mode', 'Dark mode'])
        find = page.locator('#ph-cmd-find')
        self.assertEqual((find.get_attribute('placeholder'), find.get_attribute('role'), find.get_attribute('aria-controls')), ('Type a command', 'combobox', 'ph-cmd-list'))
        page.keyboard.press('ArrowUp')
        self.assertEqual(page.locator('#' + find.get_attribute('aria-activedescendant')).inner_text(), 'Dark mode')
        page.keyboard.press('Enter')
        self.assertEqual(page.evaluate('document.documentElement.dataset.theme'), 'dark')
        page.keyboard.press('Alt+Space')
        page.keyboard.type('zzz')
        self.assertEqual(page.locator('#ph-cmd-none').inner_text(), 'No command found.')
        page.keyboard.press('Enter')
        self.assertTrue(page.locator('#ph-commands').is_visible())
        page.keyboard.press('Control+a')
        page.keyboard.type('alert')
        page.keyboard.press('Enter')
        self.settle(page)
        self.assertEqual((self.at(page), page.locator('#ph-filetabs [aria-selected=true]').inner_text()), ('#admin', 'Alerts'))
        page.keyboard.press('Alt+Space')
        page.keyboard.type('leave cal')
        page.keyboard.press('Enter')
        self.settle(page)
        self.assertEqual(self.at(page), '#erpnext')
        self.assertTrue(self.frame(page, '/desk/leave'))
        page.keyboard.press('Alt+Space')
        page.keyboard.type('lock')
        page.keyboard.press('Enter')
        self.settle(page)
        self.assertEqual(self.said(page, 'lock'), [[]])
        self.assertFalse(page.locator('#ph-say').is_visible())

    def test_lock_in_the_menu_and_when_it_did_not_work(self):
        page = self.desk()
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Commands', 'Lock', 'Sign out'])
        page.evaluate('LOCKS=false')
        page.click('#ph-lock')
        self.assertEqual(page.locator('#ph-say-text').inner_text(), 'It did not work. The screen is not locked. Try again.')
        page.keyboard.press('Enter')
        self.assertFalse(page.locator('#ph-say').is_visible())
        old = self.desk(first='window.CAN=[];')
        old.click('#ph-user')
        self.assertEqual(old.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Commands', 'Sign out'])

    def test_switch_off_on_a_thin_client(self):
        page = self.thin()
        page.click('#ph-user')
        self.assertEqual(page.locator('#ph-user-menu .ph-row:visible').all_inner_texts(), ['About', 'Commands', 'Lock', 'Sign out', 'Switch off'])
        asked = lambda: [m['type'] for m in page.evaluate('SENT') if m['type'].endswith('-ask')]
        self.frame(page, 'mail.example').evaluate("document.title='dirty'")

        def off(answer=''):
            page.evaluate("document.getElementById('ph-switch-off').click()")
            for _ in range(20):
                page.clock.run_for(100)
                page.wait_for_timeout(10)
        off()
        self.assertEqual(page.locator('#ph-off-text').inner_text(), 'You have unsaved work in Mail. If you switch off now, it will be lost.')
        self.assertEqual(page.locator('#ph-off button').all_inner_texts(), ['Keep working', 'Switch off anyway'])
        page.keyboard.press('Enter')
        self.assertEqual(asked(), [], 'Keep working is the first choice')
        off()
        page.keyboard.press('Escape')
        self.assertEqual(asked(), [])
        for code, text in (('busy', 'The thin client is installing something. Try again in a few minutes.'),
                           ('other-desk-signed-in', 'Someone else is still signed in on this thin client. It was not switched off.'),
                           *((c, 'It did not work. The thin client is still on. Try again.') for c in ('failed', 'kept-on', 'not-signed-in'))):
            page.evaluate("c=>{ANSWERS={'switch-off':{ok:false,error:c}}}", code)
            off()
            page.click('#ph-off button[value=leave]')
            page.wait_for_timeout(50)
            self.assertEqual(page.locator('#ph-say-text').inner_text(), text)
            page.click('#ph-say button')
        page.evaluate("ANSWERS={'switch-off':{ok:true},lock:{ok:true}}")
        page.evaluate("document.getElementById('ph-lock').click()")
        page.wait_for_timeout(50)
        self.assertEqual(asked()[-1:], ['thinclient-lock-ask'])
        self.assertFalse(page.locator('#ph-say').is_visible())
        # an answer to another question, or from an application's page, is not taken; still signed in
        page.evaluate("ANSWERS={}")
        off()
        page.click('#ph-off button[value=leave]')
        page.wait_for_timeout(50)
        ident = page.evaluate('SENT').pop()['id']
        page.evaluate("postMessage({type:'thinclient-switch-off',id:'h0',ok:true},location.origin)")
        self.frame(page, 'mail.example').evaluate("i=>top.postMessage({type:'thinclient-switch-off',id:i,ok:true},'*')", ident)
        self.settle(page, 3000)
        signed_out = lambda: any('finish_logout' in a[1] for a in self.asked)
        self.assertFalse(signed_out())
        # yes: the Desk signs out by itself, and does not ask about the unsaved work a second time
        page.evaluate("i=>postMessage({type:'thinclient-switch-off',id:i,ok:true},location.origin)", ident)
        page.wait_for_timeout(50)
        self.assertFalse(page.locator('#ph-leave').is_visible())
        self.run_on(page, 3000)
        page.wait_for_timeout(200)
        self.assertTrue(signed_out())

    def test_a_link_opens_in_the_running_desk_and_replaces_nothing_unsaved(self):
        page = self.desk()
        page.evaluate("window.MARK=1;document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        loaded = erp.evaluate('LOADED')
        page.evaluate("document.querySelector('[data-app-id=drive]').click();ON['open-link']({path:'/desk/task/T-1'})")
        self.settle(page)
        self.assertEqual((self.at(page), erp.evaluate('location.pathname'), erp.evaluate('ROUTED')), ('#erpnext', '/desk/task/T-1', ['/desk/task/T-1']))
        erp.evaluate('DIRTY=true')
        page.evaluate("ON['open-link']({path:'/desk/task/T-2'});ON['open-link']({path:'/desk/../api/method/x'})")
        self.settle(page, 8000)
        self.assertEqual(erp.evaluate('location.pathname'), '/desk/task/T-1')
        erp.evaluate('DIRTY=false')
        self.settle(page, 3000)
        self.assertEqual((erp.evaluate('location.pathname'), erp.evaluate('LOADED')), ('/desk/task/T-2', loaded))
        # a file opens beside, in a tab of its own; another site's page is told where to go
        page.evaluate("ON['open-link']({site:'drive',path:'/external-onlyoffice/personal/a/x.xlsx?fileId=f1'})")
        self.settle(page)
        self.assertEqual(page.locator('#ph-filetabs [role=tab]').all_inner_texts(), ['Drive', 'x.xlsx'])
        page.evaluate("ON['open-link']({site:'mail',path:'/mail/message/1'})")
        self.settle(page)
        self.assertEqual((self.at(page), self.frame(page, 'mail.example').evaluate('OPENED')), ('#mail', '/mail/message/1'))
        self.assertEqual(page.evaluate('MARK'), 1, 'the Desk was never loaded again')

    def test_a_file_waits_for_room(self):
        page = self.desk()
        for i in range(5):
            page.evaluate("i=>ON['open-link']({site:'drive',path:'/external-onlyoffice/personal/a/x'+i+'.xlsx?fileId=f'+i})", i)
        self.settle(page, 3000)
        tabs = lambda: page.locator('#ph-filetabs [role=tab]').all_inner_texts()
        self.assertEqual(tabs(), ['Drive', 'x0.xlsx', 'x1.xlsx', 'x2.xlsx', 'x3.xlsx'])
        page.locator('#ph-filetabs [aria-label="Close x1.xlsx"]').click()
        self.settle(page, 3000)
        self.assertEqual(tabs(), ['Drive', 'x0.xlsx', 'x2.xlsx', 'x3.xlsx', 'x4.xlsx'])

    def test_a_link_from_the_thin_client(self):
        page = self.thin()
        sent = lambda kind: [m for m in page.evaluate('SENT') if m['type'] == kind]
        self.assertEqual(sent('hello'), [{'source': 'desk', 'type': 'hello', 'can': ['open-link', 'blocked']}])
        page.evaluate("postMessage({source:'thinclient',type:'hello'},location.origin);postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-9'},location.origin);postMessage({source:'thinclient',type:'open-link',path:'/api/x'},location.origin)")
        self.settle(page)
        self.assertEqual(len(sent('hello')), 2)
        self.assertEqual([m['ok'] for m in sent('open-link')], [True, False])
        self.assertEqual(self.at(page), '#erpnext')
        # a message from an application's page is not taken
        self.frame(page, 'mail.example').evaluate("top.postMessage({source:'thinclient',type:'open-link',path:'/desk/x'},'*')")
        self.settle(page)
        self.assertEqual(len(sent('open-link')), 2)

    def test_the_thin_client_is_answered_before_unsaved_work_is_asked_about(self):
        # it loads the Desk again after 2 seconds without an answer, which would lose the work
        page = self.thin()
        page.evaluate("window.MARK=1;document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        erp = self.frame(page, '/desk/setup/home')
        erp.evaluate('DIRTY=true')
        sent = lambda: [m['ok'] for m in page.evaluate('SENT') if m['type'] == 'open-link']
        page.evaluate("postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-9'},location.origin)")
        page.wait_for_timeout(50)     # the page's own clock stands still: the pages were not asked yet
        self.assertEqual((sent(), erp.evaluate('location.pathname')), ([True], '/desk/setup/home'))
        self.settle(page, 8000)
        self.assertEqual((sent(), erp.evaluate('location.pathname')), ([True], '/desk/setup/home'))
        # the same with the sign-out question open
        page.evaluate("document.getElementById('ph-signout').click()")
        self.settle(page, 2000)
        self.assertTrue(page.is_visible('#ph-leave'))
        page.evaluate("postMessage({source:'thinclient',type:'open-link',path:'/desk/task/T-10'},location.origin)")
        page.wait_for_timeout(50)
        self.assertEqual(sent(), [True, True])
        page.click('#ph-leave button[value=stay]')
        erp.evaluate('DIRTY=false')
        self.settle(page, 3000)
        self.assertEqual((erp.evaluate('location.pathname'), page.evaluate('MARK')), ('/desk/task/T-10', 1))

    BLOCKED = "postMessage({source:'thinclient',type:'blocked'},%s)"

    def test_a_page_that_is_not_allowed(self):
        page = self.thin()
        # not from an application's page
        self.frame(page, 'mail.example').evaluate("top." + self.BLOCKED % "'*'")
        self.settle(page)
        self.assertFalse(page.is_visible('#ph-say'))
        page.evaluate(self.BLOCKED % 'location.origin')
        self.settle(page)
        self.assertEqual(page.inner_text('#ph-say-text'), 'That page is not allowed on this thin client.')
        page.keyboard.press('Enter')
        self.assertFalse(page.is_visible('#ph-say'))

    def test_the_windows_client_has_no_such_message(self):
        page = self.desk()
        page.evaluate(self.BLOCKED % 'location.origin')
        self.settle(page)
        self.assertFalse(page.is_visible('#ph-say'))


if __name__ == '__main__':
    unittest.main()
