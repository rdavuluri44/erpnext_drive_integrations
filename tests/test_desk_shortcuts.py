"""The person's menu, "Shortcuts", "Minimise" and About (owner, 28 December 2026).

- One list of the keys, portal/shortcuts.json. `Listed` fails when a source below handles a key that is in no line of its own program
  and in none of its `unlisted` entries ("in") either. Another program's keys join by adding its file to SOURCES.
- The box shows only what works on this computer.
- About in three parts, without a Close button; "More" opens a column to the right.

Written with AI assistance.
"""
import ast
import importlib.util
import json
import re
import unittest
from pathlib import Path

from tests import desk_keys_page as shared
from tests import test_desk_windows_client as wc

ROOT = Path(__file__).resolve().parents[1]
PORTAL = ROOT / 'erpnext_drive_integrations/portal'
LIST = json.loads((PORTAL / 'shortcuts.json').read_text(encoding='utf-8'))
MAIN = ['ownCloud Infinite Scale', 'ONLYOFFICE Docs', 'Stalwart', 'Paperless-ngx', 'Synapse', 'authentik']
# Each source, its name in "in" of `unlisted`, and the parts of the list that are its own.
SOURCES = {'erpnext_drive_integrations/www/place_holder.html': ('desk', ('Desk', 'Calculator')),
           'integrations/desktop-client/app/src/core.js': ('windows', ('Desk', 'Apps and Browser')),
           'erpnext_drive_integrations/public/admin_console/core.js': ('admin', ('Admin pages',))}
# The thin client's, read as soon as they are in the tree.
THIN = 'integrations/thinclient/rootfs/usr/share/thinclient/'
THIN_SOURCES = {THIN + name: ('thin', ('Desk', 'Apps and Browser')) for name in (
    'web-extension/keys.js', 'web-extension/files.js', 'web-extension/blocked.js', 'consent-extension/ctrl-words.js', 'consent-extension/no-reload.js',
    'pages/lock.html', 'sway/config')}
# A key's name as a browser tells it; other texts the sources compare with (an error's code, a sign of the calculator) are none.
NAME = re.compile(r'^(?:[^\s]| |F\d{1,2}|Key[A-Z]|Arrow(?:Left|Right|Up|Down)|Page(?:Up|Down)|Backquote|Semicolon|Space|Tab|Enter|Escape|Home|End|Insert|'
                  r'Delete|Backspace|Control|Shift|Alt|Meta|ContextMenu|PrintScreen|BrowserRefresh)$')
WORDS = re.compile(r"'((?:app|tab)-(?:next|previous)|commands|home)'")
KEY, TEXT = r'(?:\bkey|\bcode|\bk|\bl)\b', r'''(['"`])((?:(?!\1).)*)\1'''
ENTRY = re.compile(r'''(?:^|[{,])\s*(?:['"]([^'"]+)['"]|(\w+))\s*:''')
NAMES = ('ArrowLeft ArrowRight ArrowUp ArrowDown PageUp PageDown Backquote Semicolon Space Tab Enter Escape Home End Insert Delete Backspace Control '
         'Shift Alt Meta ContextMenu PrintScreen BrowserRefresh').split() + ['F%d' % n for n in range(1, 25)] + ['Key' + c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ']
ONLY_KEY = re.compile(r'^(?:F\d{1,2}|Key[A-Z]|Arrow\w+|Page(?:Up|Down)|Backquote|Semicolon|Escape|Insert|Delete|Backspace|ContextMenu|PrintScreen|BrowserRefresh)$')


def sources():
    return {**SOURCES, **{name: own for name, own in THIN_SOURCES.items() if (ROOT / name).exists()}}


def bound(text):
    """The keys of sway's settings: the last part of what follows bindsym, "Ctrl+Shift+w"."""
    other = {'Return': 'Enter', 'KP_Enter': 'Enter', 'space': 'Space', 'grave': 'Backquote', 'Left': 'ArrowLeft', 'Right': 'ArrowRight', 'Up': 'ArrowUp',
             'Down': 'ArrowDown', 'Prior': 'PageUp', 'Next': 'PageDown', 'BackSpace': 'Backspace', 'Print': 'PrintScreen'}
    keys = [b.split('+')[-1] for b in re.findall(r'^\s*bindsym\s+(?:--\S+\s+)*(\S+)', text, re.M)]
    return {other.get(k, k) for k in keys}


def keys_in(name, text):
    return bound(text) if name.endswith('sway/config') else handled(text)


def handled(text):
    """The keys a source compares with or looks up."""
    found = [m[-1] for m in re.findall(KEY + r'\s*[!=]==?\s*' + TEXT, text)] + [m[1] for m in re.findall(TEXT + r'\s*[!=]==?\s*(?:\w+\.)*' + KEY, text)]
    for part in re.findall(r'\[([^\[\]]*)\]\)?\s*\.(?:includes|has|indexOf)\(\s*(?:\w+\.)*' + KEY, text):
        found += [t[1] for t in re.findall(TEXT, part)]
    found += [m[1] for m in re.findall(r'\bcase\s+' + TEXT + r'\s*:', text)]
    for part in re.findall(r'\{([^{}]*)\}\s*\[\s*(?:\w+\.)*' + KEY, text):
        found += [a or b for a, b in ENTRY.findall(part)]
    for name in set(re.findall(r'(\w+)\[\s*(?:\w+\.)*' + KEY + r'\s*\]', text)):
        for part in re.findall(r'\b' + re.escape(name) + r'\s*=\s*\{([^{}]*)\}', text):
            found += [a or b for a, b in ENTRY.findall('{' + part)]
    # a table with a name, used somewhere else: only names that can be nothing but a key
    found += [k for k in (a or b for a, b in ENTRY.findall(text)) if ONLY_KEY.match(k)]
    # a list, a Set or a Map with a name, asked with the key
    for name in set(re.findall(r'(\w+)\.(?:includes|has|get|indexOf)\(\s*(?:\w+\.)*' + KEY, text)):
        for part in re.findall(r'\b' + re.escape(name) + r'\s*=\s*(?:new (?:Set|Map)\()?(\[.*?\])\s*\)?\s*[;,\n]', text, re.S):
            found += [t[1] for t in re.findall(TEXT, part[:2000])]
    # a regular expression tried on the key, and the key in small letters
    for part in re.findall(r'/((?:\\.|[^/\n])+)/\w*\.test\(\s*(?:\w+\.)*' + KEY, text):
        found += [w for w in re.findall(r'\w+', part) if ONLY_KEY.match(w)]
    small = [m[1] for m in re.findall(KEY + r'\.toLowerCase\(\)\s*[!=]==?\s*' + TEXT, text)]
    found += [next((k for k in NAMES if k.lower() == w), w) for w in small]
    return {k for k in found if NAME.match(k)}


def words(text, program):
    """What the Desk and the two programs around it make of a key; elsewhere such a word is something else."""
    return set(WORDS.findall(text)) if program in ('desk', 'windows', 'thin') else set()


def listed(program, parts):
    return ({c for app in LIST['apps'] if app['name'] in parts for line in app['keys'] for c in line['code']}
            | {c for u in LIST['unlisted'] if program in u['in'] for c in u['code']})


def for_desk():
    spec = importlib.util.spec_from_file_location('desk_shortcuts', PORTAL / 'shortcuts.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Listed(unittest.TestCase):
    def test_every_key_the_code_handles_is_in_the_list(self):
        for name, own in sources().items():
            text = (ROOT / name).read_text(encoding='utf-8')
            keys = keys_in(name, text) | words(text, own[0])
            self.assertTrue(keys, name)
            self.assertEqual(sorted(keys - listed(*own)), [], name + ': add the key to portal/shortcuts.json')

    def test_a_new_key_is_found(self):
        self.assertEqual(handled("if(e.key==='F7'||e.code === 'KeyJ')x();if(k==='Insert')y();e.code==='too-large'"), {'F7', 'KeyJ', 'Insert'})

    PLANTED = ("if(e.key==='%s')x();", "if(e.key!=='%s')return;", 'if(e.code == "%s")x();', "if('%s'===k)x();", "if(['Escape','%s'].includes(e.key))x();",
               'if(new Set(["%s"]).has(input.key))x();', "switch(e.key){case '%s':x();}", 'switch(k){case "%s": x();}', "const go={%s:x}[e.key];",
               "const go={ArrowDown:1,'%s':2}[e.key];", 'const TABLE = {\n  "%s": x,\n};',
               "const K=['%s'];if(K.includes(e.key))x();", "const T={Escape: 1, '%s': 2};if(T[e.code])x();", "const SOME=new Set(['Escape', '%s']);if(SOME.has(e.key))x();",
               'const DO = new Map([["%s", x]]);\nDO.get(event.key)?.();', "if(/^(Escape|%s)$/.test(e.key))x();")

    def test_a_planted_key_fails_in_each_form_and_each_source(self):
        for name, own in sources().items():
            if name.endswith('sway/config'):
                continue
            text = (ROOT / name).read_text(encoding='utf-8')
            for form in self.PLANTED + ("if(e.key.toLowerCase()==='%s')x();",):
                self.assertEqual(handled(text + '\n' + form % ('f7' if 'toLowerCase' in form else 'F7')) - listed(*own), {'F7'}, (name, form))

    def test_the_keys_of_sway(self):
        text = "bindsym --to-code Mod1+F4 nop\nmode \"x\" {\n  bindsym --to-code Ctrl+Shift+w nop\n  bindsym Return exec y\n}\n# bindsym F9 nop\n"
        self.assertEqual(bound(text), {'F4', 'w', 'Enter'})
        self.assertEqual(bound(text + 'bindsym Mod4+F7 exec z') - listed('thin', ('Desk',)), {'F7'})

    def test_a_key_of_another_program_is_no_excuse(self):
        client = 'integrations/desktop-client/app/src/core.js'
        text = (ROOT / client).read_text(encoding='utf-8')
        for form in self.PLANTED:
            self.assertEqual(handled(text + '\n' + form % 'Delete') - listed(*SOURCES[client]), {'Delete'}, form)

    def test_the_form(self):
        for app in LIST['apps']:
            for line in app['keys']:
                self.assertLessEqual(set(line), {'keys', 'does', 'on', 'code', 'needs'})
                self.assertTrue(line['keys'] and line['does'] and line['code'] and line['on'])
                self.assertLessEqual(set(line['on']), {'windows', 'thin', 'browser'})
                self.assertLessEqual(set(line.get('needs', {})), set(line['on']) - {'browser'}, 'a word for a client that shows the line')
                self.assertTrue(all(isinstance(word, str) and word for word in line.get('needs', {}).values()))
        self.assertTrue(all(u['code'] and u['why'] and u['in'] and set(u['in']) <= {own[0] for own in {**SOURCES, **THIN_SOURCES}.values()} for u in LIST['unlisted']))
        self.assertLessEqual({part for own in SOURCES.values() for part in own[1]}, {app['name'] for app in LIST['apps']})

    def test_a_line_that_waits_is_not_shown(self):
        shown = {(app['name'], line['does']) for app in for_desk().for_desk() for line in app['keys']}
        self.assertTrue(shown)
        for line in LIST['waiting']:
            self.assertEqual(set(line), {'app', 'keys', 'does', 'on', 'code', 'why'})
            self.assertTrue(all(line.values()), line)
            self.assertLessEqual(set(line['on']), {'windows', 'thin', 'browser'})
            self.assertNotIn((line['app'], line['does']), shown)

    def test_every_line_of_the_windows_client_is_pressed_in_its_checks(self):
        source = (ROOT / 'integrations/desktop-client/app/tests/e2e/check.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        tables = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') in ('APP_KEYS', 'KEYS_ELSEWHERE')}
        parts = next(ast.get_source_segment(source, node) for node in tree.body if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'PARTS')
        listed_here = {key for line in [line for app in LIST['apps'] for line in app['keys']] + LIST['waiting'] if 'windows' in line['on'] for key in line['keys']}
        self.assertEqual(sorted(listed_here - set(tables['APP_KEYS']) - set(tables['KEYS_ELSEWHERE'])), [])
        for name in {'app_keys', *tables['KEYS_ELSEWHERE'].values()}:
            self.assertRegex(parts, r'\b%s\b' % name, 'a check that runs')

    def test_the_page_gets_no_names_of_the_source_and_opens_without_the_list(self):
        module = for_desk()
        apps = module.for_desk()
        self.assertEqual([a['name'] for a in apps], [a['name'] for a in LIST['apps']])
        self.assertFalse(any('code' in k for a in apps for k in a['keys']))
        module.LIST = PORTAL / 'no-such-file'
        self.assertEqual(module.for_desk(), [])


ABOUT = {'ours': {'name': 'erpnext_drive_integrations', 'version': '1.2.3'},
         'frappe_apps': [{'name': 'frappe', 'title': 'Frappe Framework', 'version': '16.1'}, {'name': 'erpnext', 'title': 'ERPNext', 'version': '16.2'}],
         'components': [{'name': n, 'version': '1'} for n in ['Redis'] + MAIN[::-1] + ['Extra %d' % i for i in range(30)]]}


@unittest.skipUnless(wc.CHROME and wc.sync_playwright, 'needs Playwright for Python and Chrome')
class InABrowser(shared.Browser):
    def setUp(self):
        self.erp = {'portal.desk.about': ABOUT}

    def rows(self, page):
        page.click('#ph-user')
        return page.locator('#ph-user-menu .ph-row:visible').all_inner_texts()

    def test_the_menu(self):
        new = self.desk(first="window.CAN=['lock','put-away'];window.EXTRA={putAway:()=>{SAID.push(['putAway']);}};")
        self.assertEqual(self.rows(new), ['About', 'Shortcuts', 'Minimise', 'Lock', 'Sign out'])
        new.click('#ph-put-away')
        self.assertEqual((self.said(new, 'putAway'), new.locator('#ph-user-menu').is_visible()), ([[]], False))
        self.assertEqual(self.rows(self.thin()), ['About', 'Shortcuts', 'Lock', 'Sign out', 'Switch off'])
        self.assertEqual(self.rows(self.desk(client=False)), ['About', 'Shortcuts', 'Sign out'])

    def test_only_the_shortcuts_of_this_computer(self):
        def shown(page):
            page.click('#ph-user')
            page.click('#ph-shortcuts-open')
            self.assertEqual(page.evaluate("(()=>{const e=document.getElementById('ph-shortcuts');return e.scrollWidth<=e.clientWidth;})()"), True)
            return page.locator('#ph-shortcut-list h3').all_text_contents(), page.locator('#ph-shortcut-list p>span:first-child').all_inner_texts()
        new = self.desk(first="window.CAN=['lock','put-away'];")
        heads, texts = shown(new)
        self.assertEqual(heads, ['Desk', 'Apps and Browser', 'Spreadsheets', 'Admin pages'])
        self.assertIn('Minimise', texts)
        self.assertEqual(new.locator('#ph-shortcut-list p', has_text='larger').locator('kbd').all_inner_texts(), ['Ctrl + plus', 'Ctrl + minus'])
        self.assertNotIn('Minimise', shown(self.desk())[1], 'the client in use cannot')
        engine = {'Find on the page', 'Print', 'Make the page larger or smaller', 'Go back to the usual size'}
        self.assertLessEqual(engine, set(texts), 'on Windows without the word')
        heads, texts = shown(self.thin())
        self.assertEqual(heads, ['Desk', 'Spreadsheets', 'Calculator', 'Admin pages'])
        self.assertNotIn('Minimise', texts)
        self.assertEqual(engine & set(texts), set(), 'an older thin client does not do them')
        newer = self.thin()
        newer.evaluate("window.thinclientInfo.can.push('keys-1229','put-away')")
        heads, texts = shown(newer)
        self.assertEqual(heads, ['Desk', 'Apps and Browser', 'Spreadsheets', 'Calculator', 'Admin pages'])
        self.assertLessEqual(engine, set(texts))
        self.assertNotIn('Minimise', texts, 'never on a thin client')
        self.assertIn('Print', newer.locator('#ph-shortcut-list section').first.locator('p>span:first-child').all_inner_texts(), 'websites do not print')
        self.assertEqual(shown(self.desk(client=False)), (['Desk', 'Spreadsheets', 'Admin pages'], ['Close a menu or box'] + [
            k['does'] for a in LIST['apps'] if a['name'] in ('Spreadsheets', 'Admin pages') for k in a['keys']]))

    def about(self, page):
        page.click('#ph-user')
        page.click('#ph-about-open')
        page.wait_for_function("document.querySelectorAll('#ph-about-others li').length>0")
        return lambda id_: page.locator('#' + id_ + ' li span:first-child').all_inner_texts()

    def test_about(self):
        page = self.desk()
        names = self.about(page)
        self.assertEqual(page.locator('#ph-about-frappe li').all_inner_texts(), ['ERPNext\n16.2', 'Frappe Framework\n16.1'])
        self.assertEqual((names('ph-about-others'), page.locator('#ph-about h3').count()), (MAIN, 2), 'no part above them')
        self.assertEqual(page.locator('#ph-about button:visible').all_inner_texts(), ['More'], 'no Close button')
        self.assertTrue(page.locator('#ph-about-repo').is_visible())
        self.assertEqual(page.inner_text('#ph-about-name'), 'erpnext_drive_integrations')
        name, client = page.locator('#ph-about-name').bounding_box(), page.locator('#ph-about-client').bounding_box()
        self.assertEqual((page.inner_text('#ph-about-client'), client['x']), ('Windows client v0.1', name['x']))
        self.assertGreaterEqual(client['y'], name['y'] + name['height'] - 2, 'beneath our name')
        plain = self.desk(client=False)
        self.about(plain)
        self.assertFalse(plain.locator('#ph-about-client').is_visible(), 'an ordinary browser is no program of ours')
        thin = self.thin()
        thin.evaluate("window.thinclientInfo={tc_desk:'',tc_version:'v1.14'}")
        self.about(thin)
        self.assertEqual(thin.inner_text('#ph-about-client'), 'Thin client v1.14')

    def test_more_opens_to_the_right_and_never_grows_down(self):
        for width in (1280, 800, 420):
            page = self.desk(client=False)
            page.set_viewport_size({'width': width, 'height': 800})
            self.about(page)
            was = page.locator('#ph-about').bounding_box()
            page.click('#ph-about-more')
            now, rest = page.locator('#ph-about').bounding_box(), page.locator('#ph-about-rest').bounding_box()
            self.assertAlmostEqual(now['y'], was['y'], delta=9)
            self.assertLessEqual(now['height'], was['height'] + 18, 'a bar to scroll sideways at most')
            self.assertLessEqual(now['x'] + now['width'], width, width)
            if width == 1280:
                self.assertAlmostEqual(now['x'], was['x'], delta=1)
                self.assertGreater(rest['x'], was['x'] + was['width'] - 40)
            self.assertEqual(page.locator('#ph-about-rest li').count(), 31)
            self.assertTrue(page.locator('#ph-about').is_visible())

    def test_a_click_anywhere_or_escape_closes(self):
        for box, opener in (('#ph-about', '#ph-about-open'), ('#ph-shortcuts', '#ph-shortcuts-open')):
            page = self.desk()
            for close in (lambda: page.locator(box + ' h3').first.click(), lambda: page.mouse.click(5, 790), lambda: page.keyboard.press('Escape')):
                page.click('#ph-user')
                page.click(opener)
                self.assertTrue(page.locator(box).is_visible())
                close()
                self.assertFalse(page.locator(box).is_visible(), box)


if __name__ == '__main__':
    unittest.main()
