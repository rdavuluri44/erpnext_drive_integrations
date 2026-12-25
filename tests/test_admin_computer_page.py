"""The admin's computer page (P364, part 2): the page's Python with the real `admin_phone`, its texts and its look, and its
script run in Node with a small stand-in for the browser and the server.

These checks fail if anybody but the admin gets more than the refusal; if another site may frame the page; if a value or
code is kept in the browser or written as HTML; if a state of the agreed table lacks its sentence; if the page calls
anything but its four calls, or changes something without the CSRF token; if two changes can be started at once; if the
values stay on the screen after 5 minutes without use; or if text, edges and buttons are harder to read or hit than agreed.
"""
import ast
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

fake = gates.fake
APP = ROOT / 'erpnext_drive_integrations'
SCRIPT = APP / 'public/custom_hr/admin-computer.js'
JS = SCRIPT.read_text(encoding='utf-8')
CSS = (APP / 'public/custom_hr/admin-computer.css').read_text(encoding='utf-8')
HTML = (APP / 'www/admin-computer.html').read_text(encoding='utf-8')
SERVER = (APP / 'custom_hr/computer_changes.py').read_text(encoding='utf-8')

NOT_ADMIN = 'Only the admin can do this.'
CODE = ('Nothing is saved yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan '
        'this code. Time left: ')
OFFLINE = 'No connection. Look on your phone to see if it was saved. This page looks again by itself.'
STALE = 'It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.'
OPENED = 'You can read the settings here. To change one, you confirm it with your key phone.'
SIGN_IN = 'You signed in a long time ago. Sign in again to go on.'
NO_ANSWER = 'No answer. Nothing was changed. Try again.'
MAY_BE_SAVED = 'The company system could not answer just now. Try again later.'
NO_SCRIPT = 'This page needs JavaScript. Switch it on in the browser.'
HIDDEN = 'Hidden, because nobody used this page for 5 minutes.'
OWNER_ONLY = 'Only the owner can change this security setting.'
NOT_HERE = 'Security settings cannot be changed from a computer. Change it on your key phone.'


class ThePage(unittest.TestCase):
    def context(self, user, roles=()):
        from erpnext_drive_integrations.www import admin_computer
        self.assertEqual(admin_computer.no_cache, 1)
        self.headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None)
        with mock.patch.object(fake, 'session', types.SimpleNamespace(user=user)), \
                mock.patch.object(fake, 'local', types.SimpleNamespace(response_headers=self.headers, flags=self.flags)), \
                mock.patch.object(fake, 'get_roles', create=True, side_effect=lambda user=None: list(roles)), \
                mock.patch.object(fake, 'Redirect', type('Redirect', (Exception,), {}), create=True) as self.redirect, \
                mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1'), create=True):
            try:
                return admin_computer.get_context(context)
            finally:
                self.assertEqual(self.headers, {'Content-Security-Policy': "frame-ancestors 'self'"})

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest')
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Fadmin-computer')

    def test_anybody_but_the_admin_gets_the_refusal_and_no_token(self):
        for user, roles in (('hr@example.com', ['HR Manager', 'HR User']), ('w@example.com', []),
                            ('Administrator', ['System Manager'])):
            context = self.context(user, roles)
            self.assertEqual((context.refusal, context.http_status_code, context.csrf_token), (NOT_ADMIN, 403, None), user)

    def test_the_admin_gets_the_page_which_is_never_kept(self):
        context = self.context('admin@example.com', ['System Manager'])
        self.assertEqual((context.refusal, context.csrf_token, context.no_cache), (None, 'csrf-1', 1))

    def test_what_the_two_pages_hold(self):
        refused, admin = [re.sub(r'\{% if refusal %\}(.*?)\{% else %\}(.*?)\{% endif %\}', lambda m: m.group(n), re.sub(
            r'\{% if not refusal %\}(.*?)\{% endif %\}', lambda m: '' if n == 1 else m.group(1), HTML, flags=re.S),
            flags=re.S) for n in (1, 2)]
        self.assertNotIn('{%', refused + admin)
        for word in ('admin-computer.js', 'csrf', OPENED, f'<span>{NO_SCRIPT}</span></p></noscript>', 'Settings', 'People'):
            self.assertIn(word, admin)
            self.assertNotIn(word, refused)
        self.assertIn('{{ refusal|e }}', refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')


class TheFiles(unittest.TestCase):
    def test_nothing_is_written_as_html_kept_or_logged(self):
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'DOMParser', 'srcdoc', 'eval(',
                     'new Function', 'localStorage', 'sessionStorage', 'indexedDB', 'document.cookie', 'caches.',
                     'console.', 'pushState', 'postMessage'):
            self.assertNotIn(word, JS + HTML, word)
        self.assertEqual(re.findall(r'history\.\w+\([^)]*\)', JS), ["history.replaceState(null, '', location.pathname + location.search)"],
                         'the address is only made shorter')

    def test_a_browser_that_kept_the_first_files_reads_the_new_ones(self):
        self.assertIn('admin-computer.css?v=2', HTML)
        self.assertIn('admin-computer.js?v=3', HTML)

    def test_nothing_comes_from_another_place(self):
        for text in (JS, CSS, HTML):
            self.assertEqual(re.findall(r'(?:https?:)?//[\w.-]+\.\w+[^\s\'"]*', text.replace('http://www.w3.org/2000/svg', '')), [])
        for address in re.findall(r'(?:src|href)="([^"]+)"', HTML):
            self.assertRegex(address, r'^(/assets/erpnext_drive_integrations/|#ac-i-|/admin-console#/settings$)')
        self.assertNotIn('url(', CSS)
        self.assertNotIn('@import', CSS)

    def test_the_agreed_sentences_word_for_word(self):
        """Section 7 of the design, "On the computer" (owner, 22 December 2026), and the owner-only refusal agreed after it;
        NO_ANSWER and NO_SCRIPT: 25 December 2026. The value's own refusal is the server's."""
        for sentence in (OPENED, NO_SCRIPT):
            self.assertIn(sentence, HTML)
        for sentence in (OWNER_ONLY, NOT_HERE, 'This is the value now. Change it first.', 'Write why, in at least 5 characters.',
                         'Show the code', CODE.removesuffix(' Time left: '), 'Time left: ', 'Cancelled. Nothing was changed.',
                         'The time is over. Nothing was changed.', 'Show a new code', STALE, 'Read again', OFFLINE, HIDDEN, NO_ANSWER,
                         'You started another change, so this one was cancelled. Nothing was changed here.',
                         'This change was stopped on your phone. Nothing was changed.', 'Sign in', 'Show again'):
            self.assertIn(f"'{sentence}'", JS)
        for sentence in (SIGN_IN, NOT_ADMIN, NOT_HERE, 'This is the value now. Change it first.'):
            self.assertIn(sentence, SERVER)

    def test_only_its_four_calls_each_as_the_server_takes_it(self):
        methods = {}
        for node in ast.parse((APP / 'custom_hr/api.py').read_text(encoding='utf-8')).body:
            for deco in getattr(node, 'decorator_list', []):
                if isinstance(deco, ast.Call) and getattr(deco.func, 'attr', '') == 'whitelist':
                    methods[node.name] = [ast.literal_eval(k.value) for k in deco.keywords if k.arg == 'methods']
        for name, method in (('list', 'GET'), ('change_start', 'POST'), ('change_status', 'GET'), ('change_cancel', 'POST')):
            self.assertEqual(methods['computer_' + name], [[method]])
        self.assertEqual(set(re.findall(r"(?:call|ask)\('(\w+)'", JS)), {'list', 'change_start', 'change_status', 'change_cancel'})
        self.assertEqual(re.findall(r'erpnext_drive_integrations\.[\w.]+', JS),
                         ['erpnext_drive_integrations.custom_hr.api.computer_', 'erpnext_drive_integrations.portal.sso.start_signin'])

    def test_readable_in_both_looks(self):
        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4) for w, c in zip((.2126, .7152, .0722), parts))

        def contrast(one, other):
            a, b = sorted((light(one), light(other)), reverse=True)
            return (a + .05) / (b + .05)
        colours = {name: pair for name, *pair in re.findall(r'--([\w-]+):light-dark\((#\w{6}),(#\w{6})\)', CSS)}
        for look in (0, 1):
            c = {name: pair[look] for name, pair in colours.items()}
            for text in ('ink', 'soft', 'accent', 'ok', 'bad'):
                for ground in ('bg', 'card'):
                    self.assertGreaterEqual(contrast(c[text], c[ground]), 7, (look, text, ground))
            self.assertGreaterEqual(contrast(c['on-accent'], c['accent']), 7)
            for ground in ('bg', 'card'):
                self.assertGreaterEqual(contrast(c['edge'], c[ground]), 3, (look, ground))
        for size in re.findall(r'font(?:-size)?:(\d+)px', CSS):
            self.assertGreaterEqual(int(size), 15)
        self.assertRegex(CSS, r'button,\.ac-button,input,select,textarea\{[^}]*min-height:48px')
        self.assertIn(':focus-visible{outline:3px', CSS)


# The browser as far as the script uses it. Setting HTML, the browser's storage or the console does not exist here, so using
# one of them fails. The steps come from Python; after each one the screen is written down.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [script, given] = process.argv.slice(1);
const {answers, steps, hash, opened} = JSON.parse(given);
class Text { constructor(text) { this.text = String(text); } get textContent() { return this.text; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.hidden = false; this.value = ''; }
  append(...all) { this.children.push(...all.map((c) => (typeof c === 'string' ? new Text(c) : c))); }
  replaceChildren(...all) { this.children = []; this.append(...all); }
  get textContent() { return this.children.map((c) => c.textContent).join(''); }
  set textContent(text) { this.children = [new Text(text)]; }
  setAttribute(name, value) { this.attrs[name] = value; }
  removeAttribute(name) { delete this.attrs[name]; }
  focus() { focused = this; }
  * all() { for (const c of this.children) if (c instanceof Node) { yield c; yield* c.all(); } }
}
let focused = null, now = 1e12, ticker = null;
const heard = {}, calls = [];
const location = {hash, pathname: '/admin-computer', search: ''}, history = {replaceState: (s, t, url) => { location.hash = ''; location.now = url; }};
const fixed = Object.fromEntries(['main', 'say', 'tabs', 'settings', 'people', 'again', 'look', 'console'].map((n) => ['ac-' + n, new Node(n)]));
const main = fixed['ac-main'], root = new Node('html');
const find = (test) => [...main.all()].find(test);
const context = {
  document: {documentElement: root, createElement: (t) => new Node(t), createElementNS: (n, t) => new Node(t),
    getElementById: (id) => fixed[id] || find((n) => n.id === id), querySelector: () => ({content: 'csrf-1'}), addEventListener() {}},
  window: {scrollTo() {}}, location, history, Date: {now: () => now}, AbortSignal: {timeout: () => null}, URLSearchParams,
  performance: {getEntriesByType: () => [{type: opened}]},
  addEventListener: (kind, fn) => { heard[kind] = fn; }, setInterval: (fn) => { ticker = fn; },
  fetch: async (url, options) => {
    const method = url.split('api.computer_')[1].split('?')[0];
    calls.push({method, http: options.method || 'GET', token: options.headers['X-Frappe-CSRF-Token'] || null,
      args: options.body ? JSON.parse(options.body) : Object.fromEntries(new URLSearchParams(url.split('?')[1]))});
    const queue = answers[method]; let answer = queue.length > 1 ? queue.shift() : queue[0];
    if (answer === 'down') throw new TypeError('no connection');
    if (answer === 'never') return new Promise(() => {});
    if (answer.late) { const at = now + answer.late * 1000; while (now < at) await new Promise(setImmediate); answer = answer.then; }
    return {ok: !answer.code, json: async () => (answer.code ? {code: answer.code,
      _server_messages: answer.says && JSON.stringify([JSON.stringify({message: answer.says})])} : {message: answer})};
  }};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(setImmediate); };
(async () => {
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
  await settle();
  const seen = [];
  for (const [what, a, b] of steps) {
    if (what === 'press') { const n = find((x) => (x.tag === 'button') && (x.attrs['aria-label'] || x.textContent) === a); if (!n) throw new Error('no button ' + a); n.onclick(); }
    if (what === 'tab') fixed['ac-' + a].onclick();
    if (what === 'type') [...main.all()].filter((x) => ['input', 'textarea'].includes(x.tag))[a].value = b;
    if (what === 'choose') { const n = find((x) => x.tag === 'select'); n.value = a; n.onchange(); }
    if (what === 'send') find((x) => x.tag === 'form').onsubmit({preventDefault() {}});
    if (what === 'wait') for (let s = 0; s < a; s++) { now += 1000; ticker(); await settle(); }
    if (what === 'asleep') now += a * 1000;
    if (what === 'move') heard.pointermove();
    await settle();
    seen.push({say: fixed['ac-say'].textContent, main: main.textContent, tabs: !fixed['ac-tabs'].hidden, focus: focused && focused.textContent,
      buttons: [...main.all()].filter((x) => ['button', 'a'].includes(x.tag)).map((x) => x.textContent),
      fields: [...main.all()].filter((x) => ['input', 'textarea'].includes(x.tag)).map((x) => x.value), address: location.now || null, look: root.attrs['data-look'] || '', back: !fixed['ac-console'].hidden,
      qr: [...main.all()].filter((x) => x.tag === 'img').map((x) => x.src), calls: calls.length, unsaved: context.window.cloudUnsaved()});
  }
  process.stdout.write(JSON.stringify({seen, calls}), () => process.exit(0));
})().catch((e) => { process.stderr.write(String(e.stack)); process.exit(1); });
"""

LATE = {'key': 'late_after', 'label': 'Late after (minutes)', 'value': '15', 'default': 7, 'range': '1 to 60',
        'owner_only': False, 'may_change': True}
LOCK = {'key': 'lock', 'label': 'Offline limit', 'value': None, 'default': 12, 'range': '1 to 24', 'owner_only': True,
        'may_change': False}
LISTED = {'pages': [{'page': 'exceptions', 'items': [LATE, LOCK]},
                    {'page': 'app', 'items': [dict(LATE, key='roles', label='Roles', value='A\nB', default=['A'])]}]}
PEOPLE = {'count': 2, 'limit': 500, 'assignable': [], 'items': [
    {'full_name': 'Person <b>One</b>', 'enabled': True, 'roles': ['HR User'], 'admin': False, 'own': True},
    {'full_name': None, 'enabled': False, 'roles': [], 'admin': False, 'own': False}]}
STARTED = {'change': 'ID-1', 'qr': '<svg onload="x()"></svg>', 'state': 'waiting', 'because': None, 'expires_in_s': 300,
           'page': 'exceptions', 'key': 'late_after', 'value': '20', 'before': '15', 'reason': 'more time <i>please</i>'}


def state(name, because=None):
    return dict(STARTED, state=name, because=because, expires_in_s=100 if name == 'waiting' else 0)


OPEN = [('press', 'Change Late after (minutes)')]
TYPED = OPEN + [('type', 0, '20'), ('type', 1, 'more time')]
SHOWN = TYPED + [('send',)]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScript(unittest.TestCase):
    def run_page(self, steps, listed=(LISTED,), hash='', opened='navigate', **answers):
        answers = {'list': list(listed), 'change_start': [STARTED], 'change_status': [state('waiting')],
                   'change_cancel': [state('cancelled', 'cancelled')], **answers}
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps({
            'answers': answers, 'steps': steps, 'hash': hash, 'opened': opened})],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = out['calls']
        return out['seen']

    def last(self, steps, **answers):
        return self.run_page(steps, **answers)[-1]

    def test_the_settings_are_read_and_a_security_setting_has_no_button(self):
        seen = self.last([('wait', 1)])
        self.assertIn('Late after (minutes)15Allowed: 1 to 60Default: 7Change', seen['main'])
        self.assertIn('Offline limitDefault (12)Allowed: 1 to 24Default: 12' + OWNER_ONLY, seen['main'])
        self.assertEqual((seen['main'].count(NOT_HERE), seen['buttons'], seen['say']), (1, ['Change'], ''))
        other = self.last([('choose', 'app')])
        self.assertIn('RolesA, B', other['main'])
        self.assertNotIn(NOT_HERE, other['main'])

    def test_the_people_are_text_and_no_sign_in_name_is_shown(self):
        seen = self.last([('tab', 'people')], listed=(LISTED, PEOPLE))
        self.assertIn('Person <b>One</b>Roles: HR User. This is youCompany system access on', seen['main'])
        self.assertIn('Name not knownNo rolesCompany system access off', seen['main'])
        self.assertNotIn('@example.com', seen['main'])
        found = self.last([('tab', 'people'), ('type', 0, 'zz'), ('send',)],
                          listed=(LISTED, PEOPLE, dict(PEOPLE, count=0, items=[])))
        self.assertIn('Nobody found.', found['main'])
        self.assertEqual(self.calls[-1]['args'], {'list_name': 'people', 'search': 'zz'})

    def test_what_is_typed_is_looked_at_first(self):
        seen = self.run_page(OPEN + [('send',), ('type', 0, '20'), ('send',), ('type', 1, ' abcd '), ('send',)])
        self.assertEqual([seen[i]['say'] for i in (1, 3, 5)], ['This is the value now. Change it first.'] +
                         ['Write why, in at least 5 characters.'] * 2)
        self.assertEqual({c['method'] for c in self.calls}, {'list'}, 'nothing was started')

    def test_what_is_typed_counts_as_unsaved_for_the_desk(self):
        # P198: the Desk's question before signing out. A change whose code is shown is kept by the server, so it is not lost.
        seen = self.run_page([('wait', 1)] + SHOWN + [('press', 'Cancel'), ('press', 'Back')])
        self.assertEqual([s['unsaved'] for s in seen], [False, False, True, True, False, False, False])
        self.assertEqual([s['unsaved'] for s in self.run_page(OPEN + [('type', 1, 'why'), ('press', 'Back')])], [False, True, False])

    def test_the_address_of_the_admin_console_only_fills_the_form_in(self):
        for hash, now, fields in (('exceptions/late_after/20', '15', ['20', '']), ('exceptions/late_after/', '15', ['', '']),
                                  ('exceptions/late_after', '15', ['15', '']), ('app/roles/C%0AD%2F1', 'A, B', ['C\nD/1', '']),
                                  ('exceptions/late_after/%3Cb%3Ex%3C%2Fb%3E', '15', ['<b>x</b>', ''])):
            seen = self.last([('wait', 60)], hash='#' + hash)
            self.assertIn('Now: ' + now, seen['main'], hash)
            self.assertEqual((seen['fields'], seen['buttons'], seen['say'], seen['tabs']),
                             (fields, ['Show the code', 'Back'], '', False), hash)
            self.assertEqual([(c['method'], c['http']) for c in self.calls], [('list', 'GET')], 'nothing was sent')
            self.assertEqual(seen['address'], '/admin-computer', 'a reload does not fill it in again')

    def test_the_look_chosen_on_the_console_comes_along_and_nothing_else_does(self):
        for look, wanted in (('dark', 'dark'), ('outdoor', 'outdoor'), ('light', 'light')):
            seen = self.last([('wait', 1)], hash='#exceptions/late_after/20/' + look)
            self.assertEqual((seen['look'], seen['fields']), (wanted, ['20', '']))
        for hash in ('#exceptions/late_after/20/red', '#exceptions/late_after/dark', '#exceptions/late_after/20'):
            self.assertEqual(self.last([('wait', 1)], hash=hash)['look'], '', hash)

    def test_the_way_back_to_the_console_is_only_for_who_came_from_it(self):
        self.assertIn('href="/admin-console#/settings" hidden>', HTML)
        for hash, back in (('', False), ('#exceptions/late_after/20', True), ('#exceptions/late_after/20/dark', True)):
            self.assertEqual(self.last([('wait', 1)], hash=hash)['back'], back, hash)

    def test_the_admin_still_gives_the_reason_and_goes_back_to_the_list(self):
        at = '#exceptions/late_after/20'
        self.assertEqual(self.last([('send',)], hash=at)['say'], 'Write why, in at least 5 characters.')
        self.assertEqual({c['http'] for c in self.calls}, {'GET'})
        self.last([('type', 1, 'more time'), ('send',)], hash=at)
        self.assertEqual(self.calls[-1]['args'], {'page': 'exceptions', 'key': 'late_after', 'value': '20', 'reason': 'more time'})
        back = self.last([('press', 'Back')], hash='#app/roles/C')
        self.assertEqual((back['fields'], 'RolesA, B' in back['main'], back['tabs']), ([], True, True))

    def test_an_address_that_leads_nowhere_shows_the_ordinary_list(self):
        for hash in ('exceptions/nothing/1', 'nothing/late_after/1', 'exceptions/late_after/%E0%A4%A', '%', 'exceptions',
                     'exceptions/late_after/1/2', '//', 'constructor/__proto__/1'):
            seen = self.last([('wait', 1)], hash='#' + hash)
            self.assertIn('Late after (minutes)15', seen['main'], hash)
            self.assertEqual((seen['fields'], seen['say'], seen['address']), ([], '', '/admin-computer'), hash)
        for hash in ('exceptions/lock/1', 'exceptions/lock'):
            seen = self.last([('wait', 1)], hash='#' + hash)
            self.assertEqual((seen['fields'], seen['say'], seen['buttons']), ([], OWNER_ONLY, ['Change']))

    def test_the_address_waits_for_the_settings_and_is_used_once(self):
        at = '#exceptions/late_after/20'
        self.assertEqual(self.last([('press', 'Read again')], listed=('down', LISTED), hash=at)['fields'], ['20', ''])
        seen = self.last([('tab', 'people'), ('tab', 'settings'), ('wait', 5)], listed=('never', PEOPLE, LISTED), hash=at)
        self.assertEqual(seen['fields'], [], 'the admin went on to something else')

    def test_the_code_is_a_picture_with_the_time_left(self):
        seen = self.run_page(SHOWN + [('wait', 28)])
        self.assertEqual(self.calls[1], {'method': 'change_start', 'http': 'POST', 'token': 'csrf-1', 'args': {
            'page': 'exceptions', 'key': 'late_after', 'value': '20', 'reason': 'more time'}})
        self.assertIn('Now15After20Reason: more time <i>please</i>' + CODE + '5:00', seen[3]['main'])
        self.assertIn(CODE + '4:32', seen[4]['main'])
        self.assertEqual(seen[4]['qr'], ['data:image/svg+xml,%3Csvg%20onload%3D%22x()%22%3E%3C%2Fsvg%3E'])
        self.assertEqual((seen[4]['buttons'], seen[4]['tabs']), (['Cancel'], False), 'one change at a time')
        self.assertEqual([c['http'] for c in self.calls[2:]], ['GET'] * len(self.calls[2:]))
        self.assertIn(len(self.calls) - 2, (6, 7), 'asked again by itself about every 4 seconds')

    def test_each_end_has_its_sentence(self):
        for end, sentence, buttons in (
                (state('done', 'saved'), 'Saved. Late after (minutes): 15 -> 20.', ['Back']),
                (state('cancelled', 'cancelled'), 'Cancelled. Nothing was changed.', ['Back']),
                (state('cancelled', 'replaced'), 'You started another change, so this one was cancelled. Nothing was changed here.', ['Back']),
                (state('cancelled', 'not_me'), 'This change was stopped on your phone. Nothing was changed.', ['Back']),
                (state('expired'), 'The time is over. Nothing was changed.', ['Show a new code', 'Back']),
                ({'code': 'sign_in_again', 'says': SIGN_IN}, SIGN_IN, ['Sign in']),
                ({'code': 'change_unknown', 'says': 'This change was not started here. Start again.'},
                 'This change was not started here. Start again.', ['Read again'])):
            seen = self.last(SHOWN + [('wait', 10)], change_status=[end])
            self.assertEqual((seen['say'], seen['buttons'], seen['qr']), (sentence, buttons, []))
            self.assertEqual(sum(c['method'] == 'change_status' for c in self.calls), 1, 'no more questions after the end')

    def test_cancel_and_what_the_server_says_to_it(self):
        seen = self.last(SHOWN + [('press', 'Cancel')])
        self.assertEqual(seen['say'], 'Cancelled. Nothing was changed.')
        self.assertEqual((self.calls[-1]['http'], self.calls[-1]['token'], self.calls[-1]['args']), ('POST', 'csrf-1', {'change': 'ID-1'}))
        late = self.last(SHOWN + [('press', 'Cancel')], change_cancel=[state('done', 'saved')])
        self.assertEqual(late['say'], 'Saved. Late after (minutes): 15 -> 20.', 'the phone was faster')

    def test_no_connection_is_said_and_the_page_looks_again(self):
        seen = self.run_page(SHOWN + [('wait', 5), ('wait', 5), ('wait', 5)],
                             change_status=['down', state('waiting'), state('done', 'saved')])
        self.assertEqual((seen[4]['say'], len(seen[4]['qr'])), (OFFLINE, 1))
        self.assertEqual((seen[5]['say'], len(seen[5]['qr'])), ('', 1))
        self.assertEqual(seen[6]['say'], 'Saved. Late after (minutes): 15 -> 20.')

    def test_changed_by_someone_else(self):
        at_start = self.last(SHOWN, change_start=[dict(STARTED, before='30')])
        self.assertEqual((at_start['say'], at_start['buttons'], at_start['qr']), (STALE, ['Read again'], []))
        self.assertEqual(self.calls[-1]['method'], 'change_cancel', 'the change nobody saw is taken back')
        moved = {'pages': [{'page': 'exceptions', 'items': [dict(LATE, value='30')]}]}
        at_end = self.last(SHOWN + [('wait', 5)], listed=(LISTED, moved), change_status=[state('expired')])
        self.assertEqual((at_end['say'], at_end['buttons']), (STALE, ['Read again']))

    def test_a_new_code_after_the_time_is_a_new_change(self):
        seen = self.last(SHOWN + [('wait', 5), ('press', 'Show a new code')], change_status=[state('expired')],
                         change_start=[STARTED, dict(STARTED, change='ID-2')])
        self.assertIn(CODE + '5:00', seen['main'])
        starts = [c['args'] for c in self.calls if c['method'] == 'change_start']
        self.assertEqual((len(starts), starts[0]), (2, starts[1]))

    def test_a_refused_start_keeps_the_form(self):
        for code, says in (('setting_invalid', 'The minutes must lie between 1 and 60.'), ('owner_only', NOT_HERE)):
            seen = self.last(SHOWN, change_start=[{'code': code, 'says': says}])
            self.assertEqual((seen['say'], seen['buttons']), (says, ['Show the code', 'Back']))
        lost = self.last(SHOWN, change_start=['down'])
        self.assertEqual((lost['say'], lost['buttons']), (NO_ANSWER, ['Show the code', 'Back']))

    def test_nothing_was_changed_is_said_only_where_it_is_true(self):
        """Reading and starting save nothing. After a code was shown the phone may have saved the change, whatever answer is
        lost then; the server's word that it ended otherwise, or a list read after its time, makes it true again."""
        end = SHOWN + [('wait', 5)]
        again = lambda name: [('press', name)]  # noqa: E731
        for steps, listed, more, says in (
                ([('wait', 1)], ['down'], {}, NO_ANSWER),
                ([('wait', 1)], ['down'], {'opened': 'reload'}, MAY_BE_SAVED),
                ([('wait', 1)], ['down'], {'opened': 'back_forward'}, MAY_BE_SAVED),
                ([('wait', 1)], ['down'], {'opened': ''}, MAY_BE_SAVED),   # the browser does not say how it was opened
                ([('tab', 'people'), ('send',)], [LISTED, PEOPLE, 'down'], {}, NO_ANSWER),
                (end, [LISTED], {'change_status': [{'code': 'limit_reached'}]}, MAY_BE_SAVED),
                (end + again('Read again'), [LISTED, 'down'], {'change_status': [{'code': 'limit_reached', 'says': 'Wait.'}]},
                 MAY_BE_SAVED),
                (end + again('Back'), [LISTED, 'down'], {'change_status': [state('done', 'saved')]}, MAY_BE_SAVED),
                (end + again('Back') + TYPED + [('send',)], [LISTED], {
                    'change_status': [state('done', 'saved')], 'change_start': [STARTED, 'down']}, NO_ANSWER),
                (end + again('Back'), [LISTED, 'down'], {'change_status': [state('cancelled', 'not_me')]}, NO_ANSWER),
                (end + again('Show a new code'), [LISTED], {
                    'change_status': [state('expired')], 'change_start': [STARTED, 'down']}, MAY_BE_SAVED)):   # the phone's last second
            self.assertEqual(self.last(steps, listed=listed, **more)['say'], says, (steps[-1], more))

    def test_two_presses_start_one_change(self):
        self.run_page(TYPED + [('send',), ('send',)], change_start=['never'])
        self.assertEqual(sum(c['method'] == 'change_start' for c in self.calls), 1)

    def test_a_computer_sign_in_that_does_not_count_sees_only_the_sentence(self):
        for code, says, buttons in (('computer_only', 'This works only on a computer where you signed in with your key phone.', []),
                                    ('not_allowed', NOT_ADMIN, []), ('sign_in_again', SIGN_IN, ['Sign in'])):
            seen = self.last([('wait', 1)], listed=({'code': code, 'says': says},))
            self.assertEqual((seen['say'], seen['main'], seen['buttons'], seen['tabs']), (says, ''.join(buttons), buttons, False))

    def test_hidden_after_five_minutes_without_use(self):
        seen = self.run_page([('wait', 299), ('move',), ('wait', 299), ('wait', 1), ('press', 'Show again')])
        self.assertIn('Late after', seen[2]['main'], 'a movement counts as use')
        self.assertEqual((seen[3]['say'], seen[3]['main'], seen[3]['tabs']), (HIDDEN, 'Show again', False))
        self.assertIn('Late after', seen[4]['main'])
        self.assertEqual(seen[4]['calls'], 2, 'read again from the server')
        asleep = self.last([('asleep', 301), ('move',)])
        self.assertEqual(asleep['main'], 'Show again', 'the first movement after a pause does not keep the values')

    def test_a_waiting_change_is_hidden_too_and_comes_back(self):
        long = dict(STARTED, expires_in_s=600)
        seen = self.run_page(SHOWN + [('wait', 301), ('press', 'Show again'), ('wait', 1)], change_start=[long],
                             change_status=[state('waiting')] * 80 + [state('done', 'saved')])
        self.assertEqual((seen[4]['say'], seen[4]['main'], seen[4]['qr']), (HIDDEN, 'Show again', []))
        self.assertEqual((seen[5]['say'], len(seen[5]['qr'])), ('', 1))
        self.assertEqual(self.calls[-1]['method'], 'change_status')

    def test_a_late_answer_never_draws_over_a_newer_screen(self):
        seen = self.last([('tab', 'people'), ('wait', 301)], listed=(LISTED, 'never'))
        self.assertEqual((seen['say'], seen['main']), (HIDDEN, 'Show again'))
        seen = self.last([('tab', 'people'), ('wait', 5)], listed=({'late': 3, 'then': LISTED}, PEOPLE))
        self.assertIn('Person <b>One</b>', seen['main'], 'the people stay')
        self.assertNotIn('Late after', seen['main'])


if __name__ == '__main__':
    unittest.main()
