"""P198, third build (owner, 25 December 2026): the Desk's keys, the person's menu, the command box and links in the running
Desk, the same on a thin client and in the Windows client (integrations/desktop-client/CONTRACT.md, sections 9 and 10).

| Keys | What they do |
| Ctrl + the key above Tab (Shift: back) | the applications in rotation; "User", the person's menu, is one of the stops |
| Ctrl+Tab (Shift: back) | the tabs of the application in front, the most recently used first |
| Alt+Space | the command box |
| Alt + the key above Tab, Alt+Home | the Desk's Home |
| F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N, Alt+F4 | nothing |
| Ctrl+PageUp/PageDown, Alt+PageUp/PageDown | not ours |

A plain browser keeps all its own keys. `InNode` runs everywhere, `InABrowser` needs Playwright and Chrome (headless).

This file: the keys. `test_desk_keys_links.py`: the menu, links and unsaved work; common: `desk_keys_page.py`. Written with AI assistance.
"""
import json
import re
import unittest

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc
from tests.desk_keys_page import APPS, BEGIN, ERP_PAGE, ORIGIN, PAGES, ROOT, SCRIPT, keys_of, part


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
            (ev('`', 'Backquote', alt=1), 'home'), (ev('²', 'Backquote', alt=1), 'home'), (ev('`', 'Quote', alt=1), ''), (ev('`', 'Backquote'), ''),
            (ev('~', 'Backquote', alt=1, shift=1), ''), (ev('~', 'Backquote', ctrl=1, alt=1, shift=1), ''), (ev('`', 'Backquote', alt=1, meta=1), ''),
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
            ({'path': '/desk/cmd?command=1&a=cmd'}, ['erpnext', '/desk/cmd?command=1&a=cmd']),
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
            '/#erpnext:/api/method/x', '/?open=//evil.example', '/insightsx', '/login', '', None, 5,
            '/desk/x?cmd=logout', '/desk/x?a=1&CMD=x', '/desk/x?%63md=x', '/desk/x?%2563md=x', '/desk/x?a%26cmd=x', '/insights?cmd', '/desk/x#?cmd=x', '/#open:/desk/x?cmd=x', '/?open=%2Fdesk%2Fx%3Fcmd%3Dx')] + [
            {'site': 'drive', 'path': '//evil.example/x'}, {'site': 'drive', 'path': 'https://evil.example/'},
            {'site': 'mail', 'path': '/mail/'}, {'site': 'erpnext', 'path': '/api/method/x'},
            {'site': 'admin', 'path': '/files/secret'}, {}, None]
        out = wc.node(part('LINK').replace('let pendingOpen', '//') +
                      'const a=%s;console.log(JSON.stringify(%s.map(d=>{const l=deskLink(d,a,%s);return l&&[l.id,l.path];})));'
                      % (json.dumps(APPS), json.dumps([y[0] for y in yes] + no), json.dumps(ORIGIN)))
        self.assertEqual(out[:len(yes)], [y[1] for y in yes])
        self.assertEqual([n for n, found in zip(no, out[len(yes):]) if found], [])

    def test_every_page_of_admin_with_something_to_type_can_say_it(self):
        # P198: a new page or field must not be forgotten by the Desk's question before signing out
        public = ROOT / 'erpnext_drive_integrations/public'
        for folder in ('admin_console', 'private_network', 'thin_client_sessions'):
            for path in sorted((public / folder).glob('*.js')):
                text = path.read_text(encoding='utf-8')
                made = re.findall(r"createElement\('(?:input|textarea|select)'\)|el\((?:rows \? )?'(?:input|textarea|select)'(?:, \{type: 'search')?|addEventListener\('submit'", text)
                if [m for m in made if 'search' not in m]:
                    self.assertIn('window.cloudUnsaved = ', text, path.name)
        self.assertIn('window.cloudUnsaved = ', (public / 'custom_hr/admin-computer.js').read_text(encoding='utf-8'))
        self.assertIn('window.cloudUnsaved() !== false', wc.SESSION)

    def test_a_site_given_as_its_origin(self):
        """The exact shape the Windows app sends (LinkOf in core.cc): {site: 'https://files.example.com', path: '/f/123'}."""
        files, mail, chat = 'https://drive.example.com', 'https://mail.example.com', 'https://chat.example.com'
        apps = APPS + [{'id': 'mail', 'url': mail + '/mail/folder/inbox'}, {'id': 'chat', 'url': chat + '/'},
                       {'id': 'one', 'url': 'https://two.example.com/'}, {'id': 'two', 'url': 'https://two.example.com/reports/',
                        'tabs': [{'url': 'https://two.example.com/reports/'}, {'url': 'https://two.example.com/lists/open'}]}]
        yes = [
            (files, '/f/3f2a%24b%21c', ['drive', '/f/3f2a%24b%21c']), (files, '/f/1?a#b', ['drive', '/f/1?a#b']),
            (files, '/external-onlyoffice/personal/a/x.xlsx?fileId=f1', ['drive', '/external-onlyoffice/personal/a/x.xlsx?fileId=f1']),
            (files, '/vault/external-onlyoffice/personal/a/x.docx?fileId=f2', ['drive', '/vault/external-onlyoffice/personal/a/x.docx?fileId=f2']),
            (files, '/vault/files/spaces/personal/a', ['drive', '/vault/files/spaces/personal/a']),
            (mail, '/mail/folder/inbox/message/1', ['mail', '/mail/folder/inbox/message/1']), (chat, '/#/room/!a:example.com', ['chat', '/#/room/!a:example.com']),
            (files, '/', ['drive', '']), (chat, '/', ['chat', '']),
            ('https://two.example.com', '/reports/7', ['two', '/reports/7']), ('https://two.example.com', '/lists/open/3', ['two', '/lists/open/3']),
            ('https://two.example.com', '/reportsx', ['one', '/reportsx']), ('https://two.example.com', '/other', ['one', '/other']),
            (ORIGIN, '/desk/task/T-1', ['erpnext', '/desk/task/T-1']), (ORIGIN, '/admin-board', None), (ORIGIN, '/api/method/x', None)]
        no = [('https://other.example.com', '/f/1'), ('https://drive.example.com.evil.example', '/f/1'), ('http://drive.example.com', '/f/1'),
              (files + '/', '/f/1'), (files + '/files', '/f/1'), (files + ':443', '/f/1'), (files + ':8443', '/f/1'), ('https://a@drive.example.com', '/f/1'),
              (files + '?x', '/f/1'), ('HTTPS://DRIVE.EXAMPLE.COM', '/f/1'), ('//drive.example.com', '/f/1'), ('javascript:alert(1)', '/f/1'), ('https://', '/f/1'),
              ('drive.example.com', '/f/1'), (files, '//evil.example/f/1'), (files, 'https://evil.example/'), (files, '/\\\\evil.example'), (files, '/a b'), (files, ''), (files, None)]
        out = wc.node(part('LINK').replace('let pendingOpen', '//') + 'const a=%s,o=%s;console.log(JSON.stringify([%s.map(([site,path])=>{const l=deskLink({site,path},a,o);return l&&[l.id,l.path];}),'
                      '["/","/place_holder?x=1","/desk/x"].map(path=>deskOwn({site:o,path},o)),deskOwn({site:%s,path:"/"},o),deskLink({site:%s,path:"/f/1"},a.filter(x=>x.id!=="drive"),o)]));'
                      % (json.dumps(apps), json.dumps(ORIGIN), json.dumps([y[:2] for y in yes] + no), json.dumps(files), json.dumps(files)))
        self.assertEqual(out[0][:len(yes)], [y[2] for y in yes])
        self.assertEqual([n for n, found in zip(no, out[0][len(yes):]) if found], [])
        self.assertEqual(out[1:], [[True, True, False], False, None], 'the last: a person without Drive')

    def test_what_is_typed(self):
        names = ['ERP', 'Drive', 'Mail', 'Chat', 'Thin clients', 'Lock', 'Sign out', 'Switch off', 'Light mode', 'Dark mode', 'Café list']
        out = wc.node(part('COMMANDS') + 'const l=%s.map(name=>({name}));console.log(JSON.stringify(["","s","li","mode da","off","cafe","zz"]'
                      '.map(t=>commandMatches(l,t).map(c=>c.name))));' % json.dumps(names))
        self.assertEqual(out[0], names)
        self.assertEqual(out[1][:2], ['Sign out', 'Switch off'])
        self.assertEqual(out[2][:3], ['Light mode', 'Café list', 'Thin clients'][:1] + out[2][1:3])
        self.assertEqual(out[3:], [['Dark mode'], ['Switch off'], ['Café list'], []])


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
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
        self.opens(page)
        self.assertEqual(page.evaluate('document.activeElement.id'), 'ph-cmd-find')
        page.keyboard.press('Escape')
        for key, app in (('Alt+Backquote', 'erpnext'), ('Alt+Home', 'erpnext'), ('Alt+Backquote', 'drive')):     # from our own page and another site's
            page.evaluate("id=>document.querySelector('[data-app-id='+id+']').click()", app)
            self.settle(page)
            (erp if app == 'erpnext' else drive).locator('#f').click()
            page.keyboard.press(key)
            self.settle(page)
            self.assertEqual(self.at(page), '', (key, app))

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
        self.assertEqual(seen, ['Alerts', 'Admin', 'Alerts', 'Devices'], 'the two last used; with Shift the least used')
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
        page.evaluate("ON.key({key:'tab-next'});ON.key('nonsense');ON.key('ctrl-up')")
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

    def test_a_key_with_an_id_is_answered_once_and_does_what_it_does_without(self):
        page = self.desk(first="if(window.top===window){window.TOLD=[];addEventListener('message',e=>{if(e.source===window&&e.data?.source==='desk')TOLD.push(e.data);});}")
        self.assertEqual(page.evaluate('TOLD.splice(0)'), [{'source': 'desk', 'type': 'hello', 'can': ['key-taken']}])
        told = lambda: (page.wait_for_timeout(40), [m['id'] for m in page.evaluate('TOLD.splice(0)') if m['type'] == 'key-taken'])[1]
        page.evaluate("document.querySelector('[data-status=mail]').click();document.querySelector('[data-app-id=drive]').click()")
        page.evaluate("ON.key({key:'app-next',id:'k1'});ON.key('ctrl-up')")
        self.assertEqual((self.at(page), told()), ('#mail', ['k1']))
        page.evaluate("ON.key({key:'app-next',id:'k2'});ON.key('ctrl-up');ON.key({key:'app-next',id:'k3'});ON.key('ctrl-up')")
        self.assertEqual((self.at(page), told()), ('#mail', ['k2', 'k3']), 'two quick ones: there and back')
        page.evaluate("ON.key({key:'app-next',id:'k4'});ON.key({key:'app-next',id:'k5'});ON.key({key:'app-previous',id:'k6'})")
        self.run_on(page, 300)
        self.assertEqual(page.locator('#ph-switcher [aria-selected=true]').inner_text(), 'Drive', 'two on, and one back with Shift')
        self.assertEqual(told(), ['k4', 'k5', 'k6'])
        page.evaluate("ON.key('ctrl-up')")
        self.assertEqual(self.at(page), '#drive')
        page.evaluate("document.body.insertAdjacentHTML('beforeend','<dialog id=asks>x</dialog>');document.getElementById('asks').showModal();ON.key({key:'app-next',id:'k7'});ON.key('ctrl-up');document.getElementById('asks').remove()")
        self.assertEqual((self.at(page), told()), ('#drive', ['k7']), 'a question is open: nothing happens, and it is answered')
        page.evaluate("for(const k of['app-next','ctrl-up',{key:'app-next'},'ctrl-up',{key:'app-next',id:7},'ctrl-up',{key:'app-next',id:'a b'},'ctrl-up',{key:'app-next',id:'x'.repeat(65)},'ctrl-up',null])ON.key(k)")
        self.assertEqual(told(), [], 'without an id there is nothing to answer')
        self.assertEqual(self.at(page), '#mail', 'five quick ones')
        # The Desk's own code fails in the middle of the key: where it looks whether a question is open.
        failed = page.evaluate("""(()=>{const was=document.querySelectorAll;let failed=0,why='';document.querySelectorAll=function(what){if(what==='dialog[open]'){failed++;throw new Error('made to fail');}return was.apply(this,arguments);};
try{ON.key({key:'app-next',id:'k8'});}catch(e){why=e.message;}finally{document.querySelectorAll=was;}return[failed,why];})()""")
        self.assertEqual(failed, [1, 'made to fail'], 'the key did fail')
        self.assertEqual(told(), ['k8'], 'it failed, and the page does not hang')
        page.evaluate("ON.key('ctrl-up');ON.key({key:'app-next',id:'k9'});ON.key('ctrl-up')")
        self.assertEqual((self.at(page), told()), ('#drive', ['k9']), 'and the next key works')

    def test_a_plain_browser_keeps_its_own_keys(self):
        page = self.desk(client=False)
        got = page.evaluate("""['F5','Tab','Home'].map(key=>{const e=new KeyboardEvent('keydown',{key,ctrlKey:key==='Tab',altKey:key==='Home',bubbles:true,cancelable:true});
            document.dispatchEvent(e);return e.defaultPrevented;})""")
        self.assertEqual(got, [False] * 3)
        self.assertFalse(self.frame(page, 'mail.example').evaluate("(()=>{const e=new KeyboardEvent('keydown',{key:'F5',bubbles:true,cancelable:true});document.dispatchEvent(e);return e.defaultPrevented;})()"))
        page.click('#ph-user')
        rows = page.locator('#ph-user-menu .ph-row:visible').all_inner_texts()
        self.assertEqual(rows, ['About', 'Shortcuts', 'Sign out'])

    def test_keys_work_while_a_page_is_still_loading(self):
        for where, name in (('/admin-alerts', 'alerts'), ('drive.example.com', 'drive')):
            page = self.desk()
            answer = self.late(page, where)
            page.keyboard.press('Alt+Space')
            page.keyboard.type(name)
            page.keyboard.press('Enter')
            self.settle(page, 100)
            page.keyboard.press('Alt+Space')              # the page behind is still empty: the key must reach the Desk
            self.assertTrue(page.locator('#ph-commands').is_visible(), name)
            page.keyboard.type('le')
            behind = answer()
            page.keyboard.type('ave')
            self.assertEqual((page.input_value('#ph-cmd-find'), behind.evaluate('GOT')), ('leave', []), name)
            page.keyboard.press('Escape')                 # closed: the keyboard goes to the page the person had opened
            self.settle(page, 1600)
            page.keyboard.type('x')
            self.assertEqual(behind.evaluate('GOT'), ['x'], name)

    def test_what_is_typed_before_the_command_box_is_there_goes_to_it(self):
        for app, where in (('erpnext', '/desk/setup/home'), ('drive', 'drive.example.com')):
            page = self.desk(first=self.HELD)
            page.evaluate("id=>document.querySelector('[data-app-id='+id+']').click()", app)
            self.settle(page, 2000)
            behind = self.frame(page, where)
            behind.wait_for_function("document.readyState==='complete'")
            behind.evaluate("window.GOT=[];addEventListener('keydown',e=>{if(e.key!=='Alt'&&!e.defaultPrevented)GOT.push(e.key);});document.getElementById('f').focus()")
            page.evaluate('HOLD=true')
            page.keyboard.press('Alt+Space')
            page.keyboard.type('le ')
            page.keyboard.press('Enter')
            page.keyboard.press('Tab')
            page.wait_for_function('HELD.length===4')
            self.assertFalse(page.locator('#ph-commands').is_visible())
            self.assertEqual((behind.evaluate('GOT'), behind.input_value('#f')), ([], ''), app + ': nothing in the page behind')
            page.evaluate('FREE()')
            self.assertEqual((page.locator('#ph-commands').is_visible(), page.input_value('#ph-cmd-find')), (True, 'le '), app)
            page.keyboard.type('x')
            self.assertEqual(page.input_value('#ph-cmd-find'), 'le x', app)
            page.keyboard.press('Escape')
            behind.evaluate("document.getElementById('f').focus()")
            page.keyboard.type('ab')
            self.assertEqual(behind.input_value('#f'), 'ab', app + ': the page has its keys again')
            # a letter sent when no box is open does nothing
            behind.evaluate("top.postMessage({source:'cloud-desk-keys',type:'key',key:'type:q'},'*')")
            self.settle(page)
            self.assertFalse(page.locator('#ph-commands').is_visible())
            self.assertEqual(self.at(page), '#' + app)

    def test_the_page_in_front_has_the_keyboard_again_when_something_closes(self):
        def box(page):
            page.keyboard.press('Alt+Space')
            self.opens(page)
            page.keyboard.press('Escape')

        def menu_by_keys(page):
            page.keyboard.press('Control+Shift+Backquote')
            page.locator('#ph-user-menu').wait_for(state='visible')
            page.keyboard.press('Escape')

        def menu_by_mouse(page):
            page.click('#ph-user')
            page.mouse.click(600, 500)

        def about(page):
            page.click('#ph-user')
            page.click('#ph-about-open')
            page.locator('#ph-about h3').first.click()

        def calculator(page):
            page.click('#ph-calc-open')
            page.keyboard.type('12')
            page.click('#ph-calc-close')

        def question(page, off=False):
            page.click('#ph-user')
            page.click('#ph-switch-off' if off else '#ph-signout')
            self.settle(page, 2000)
            page.click(('#ph-off' if off else '#ph-leave') + ' button[value=stay]')
        for thin, steps in ((False, (box, menu_by_keys, menu_by_mouse, about, question)), (True, (box, calculator, lambda p: question(p, True)))):
            for app, where in (('erpnext', '/desk/setup/home'), ('drive', 'drive.example.com')):
                page = self.thin() if thin else self.desk()
                page.evaluate("id=>document.querySelector('[data-app-id='+id+']').click()", app)
                self.settle(page, 2000)
                front = self.frame(page, where)
                front.evaluate('DIRTY=true')
                text = ''
                for i, step in enumerate(steps):
                    front.click('#f')
                    step(page)
                    self.settle(page, 300)
                    page.keyboard.type(str(i))
                    text += str(i)
                    self.assertEqual(front.input_value('#f'), text, (thin, app, i))
                # a frame inside the page, as the editor in Drive
                front.evaluate(self.NESTED)
                for _ in range(100):
                    inner = [f for f in front.child_frames if f.name == 'inner']
                    if inner and inner[0].query_selector('#g'):
                        break
                    page.wait_for_timeout(20)
                inner[0].click('#g')
                steps[0](page)
                self.settle(page, 300)
                page.keyboard.type('n')
                self.assertEqual((inner[0].input_value('#g'), front.input_value('#f')), ('n', text), (thin, app))
                front.click('#f')
                # a field of the Desk's own that had the keyboard keeps it
                if not thin:
                    page.evaluate("const i=document.createElement('input');i.id='own';document.getElementById('ph-top').append(i);i.focus()")
                    page.keyboard.press('Alt+Space')
                    page.keyboard.press('Escape')
                    self.settle(page, 300)
                    page.keyboard.type('z')
                    self.assertEqual((page.input_value('#own'), front.input_value('#f')), ('z', text))

    def test_only_the_person_moves_the_keyboard_while_something_is_open(self):
        def box(page):
            page.keyboard.press('Alt+Space')

        def menu(page):
            page.keyboard.press('Control+Shift+Backquote')

        def strip(page):
            page.keyboard.down('Control')
            page.keyboard.press('Backquote')
            self.run_on(page, 300)

        def question(page):
            page.evaluate("document.getElementById('ph-signout').click()")
            self.run_on(page, 1000)
        for opened, what in ((box, '#ph-commands'), (menu, '#ph-user-menu'), (strip, '#ph-switcher'), (question, '#ph-leave')):
            page = self.desk()
            page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
            self.settle(page, 1000)
            self.frame(page, '/desk/setup/home').evaluate('DIRTY=true')
            answer = self.late(page)
            page.evaluate("document.querySelector('[data-app-id=admin]').click()")
            page.get_by_role('tab', name='Alerts').click()
            self.settle(page, 100)
            opened(page)
            self.assertTrue(page.locator(what).is_visible(), what)
            focus = page.evaluate_handle('document.activeElement')
            behind = answer()
            page.keyboard.press('a')
            behind.evaluate('take()')                     # and once more, long after it loaded
            page.wait_for_timeout(100)
            page.keyboard.press('b')
            self.assertEqual(behind.evaluate('GOT'), [], what)
            self.assertTrue(page.locator(what).is_visible(), what)
            self.assertTrue(focus.evaluate('e=>e===document.activeElement'), what)
            if opened is box:
                self.assertEqual(page.input_value('#ph-cmd-find'), 'ab')
            if opened is strip:
                page.keyboard.up('Control')
                self.settle(page)
                self.assertEqual(self.at(page), '#erpnext', 'letting go of Ctrl reaches the strip')
            if opened is question:
                page.keyboard.press('Enter')
                self.settle(page)
                self.assertFalse(any('finish_logout' in a[1] for a in self.asked), 'Enter answers the question: stay')
            if opened is menu:
                page.keyboard.press('Escape')
                self.assertFalse(page.locator(what).is_visible())

    def test_a_page_that_has_the_keyboard_already_is_not_disturbed(self):
        # seen on GitHub: taken away and given back once more, and a letter typed just then was lost
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 2000)
        front = self.frame(page, '/desk/setup/home')
        front.click('#f')
        page.keyboard.press('Alt+Space')
        self.opens(page)
        front.evaluate("()=>{window.LOST=0;document.getElementById('f').addEventListener('blur',()=>LOST++);"
                       "top.document.getElementById('ph-commands').close();document.getElementById('f').focus();}")
        self.settle(page, 500)
        page.keyboard.type('ab')
        self.assertEqual((front.input_value('#f'), front.evaluate('LOST')), ('ab', 0))

    def test_a_thin_client_without_volume_leaves_the_persons_menu_open(self):
        # it is asked at the start and given up after 5 seconds; that closed any menu that was open just then
        page = self.thin()
        page.click('#ph-user')
        self.run_on(page, 6000)
        self.assertTrue(page.locator('#ph-vol').is_hidden())
        self.assertTrue(page.locator('#ph-user-menu').is_visible())

    def test_a_click_beside_an_open_menu_closes_it_and_the_next_one_is_the_pages(self):
        page = self.desk()
        page.evaluate("document.querySelector('[data-app-id=erpnext]').click()")
        self.settle(page, 1000)
        erp = self.frame(page, '/desk/setup/home')
        erp.evaluate("window.HITS=0;addEventListener('pointerdown',()=>HITS++)")
        page.click('#ph-user')
        page.mouse.click(600, 500)
        self.assertEqual((page.locator('#ph-user-menu').is_visible(), erp.evaluate('HITS')), (False, 0))
        page.mouse.click(600, 500)
        self.assertEqual(erp.evaluate('HITS'), 1)

    def test_the_command_box_with_the_keyboard_alone(self):
        own = [{'name': 'Leave calendar', 'site': '', 'path': '/desk/leave'}, {'name': 'Elsewhere', 'site': '', 'path': '/api/method/x'}]
        page = self.desk(commands=own)
        page.keyboard.press('Alt+Space')
        names = page.locator('#ph-cmd-list [role=option] span').all_inner_texts()
        self.assertEqual(names, ['ERP', 'Drive', 'Mail', 'Chat', 'Admin', 'Approvals', 'Tasks', 'Alerts', 'Devices', 'Leave calendar', 'Lock', 'Sign out', 'Light mode', 'Dark mode'])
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
        self.opens(page)
        page.wait_for_function("document.getElementById('ph-cmd-find').value==='leave cal'")
        page.keyboard.press('Enter')
        for _ in range(10):      # a page that loads slowly is first asked for unsaved work
            self.settle(page, 500)
            if self.at(page) == '#erpnext':
                break
        self.assertEqual(self.at(page), '#erpnext')
        self.assertTrue(self.frame(page, '/desk/leave'))
        page.keyboard.press('Alt+Space')
        self.opens(page)
        page.keyboard.type('lock')
        page.keyboard.press('Enter')
        self.settle(page)
        self.assertEqual(self.said(page, 'lock'), [[]])
        self.assertFalse(page.locator('#ph-say').is_visible())


if __name__ == '__main__':
    unittest.main()
