"""The settings, people, history and support views of the admin console (/admin-console): the four scripts run in Node with
a small stand-in for the browser and for the shell (public/admin_console/core.js, tested in test_admin_console_page).

These checks fail if a view calls anything but its reads, or sends anything; if a value is written as HTML or kept in the
browser; if an owner-only setting gets an editor or a button; if a part that failed looks like a zero or takes the rest of
the view with it; if a late answer draws over a newer one; or if a colour pair or a target is worse than agreed.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / 'erpnext_drive_integrations'
HERE = APP / 'public/admin_console'
NAMES = ('settings', 'people', 'history', 'support')
JS = {name: (HERE / f'{name}.js').read_text(encoding='utf-8') for name in NAMES}
CSS = (HERE / 'views.css').read_text(encoding='utf-8')
BOARD = 'erpnext_drive_integrations.admin_board.'
SETTINGS, IMPACT = BOARD + 'console_settings.settings', BOARD + 'console_settings.impact'
HISTORY, MAP = BOARD + 'console_history.history', BOARD + 'console.job_map'
PEOPLE = 'erpnext_drive_integrations.custom_hr.api.computer_list'
OWNER_ONLY = 'Only the owner can change this security setting.'
CHANGE = 'Change it with your key phone'
SAME = 'This is the value now. Change it first.'
UNCOUNTED = 'How many people this touches is not counted here.'
WHEN_UNKNOWN = 'This page does not know when a new value starts to count.'


class TheSeams(unittest.TestCase):
    """What the server's files send and what these scripts read must be the same words."""

    def test_every_time_a_change_counts_from_has_its_sentence(self):
        facts = (APP / 'admin_board/setting_facts.py').read_text(encoding='utf-8')
        sent = set(re.findall(r"'(\w+)'", ' '.join(re.findall(r'^(?:NOW|NEW_ONES|WAITS_FINISH|NEXT_LIST), .*$', facts, re.M))))
        when = re.search(r'const WHEN = \{(.*?)\n  \};', JS['settings'], re.S).group(1)
        self.assertEqual(sent, set(re.findall(r'^    (\w+): \(', when, re.M)))
        self.assertEqual(len(sent), 12)

    def test_every_call_of_the_page_is_a_read_of_the_server(self):
        for call in (SETTINGS, IMPACT, HISTORY, MAP, BOARD + 'console.needs_you'):
            module, _dot, name = call.removeprefix('erpnext_drive_integrations.').rpartition('.')
            code = (APP / (module.replace('.', '/') + '.py')).read_text(encoding='utf-8')
            self.assertRegex(code, r"@frappe\.whitelist\(methods=\['GET'\]\)\n(?:@.*\n)?def " + name + r'\(', call)


class TheFiles(unittest.TestCase):
    def test_nothing_is_written_as_html_kept_sent_or_fetched_elsewhere(self):
        for name, script in JS.items():
            for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'DOMParser', 'srcdoc', 'eval(',
                         'new Function', 'Storage', 'indexedDB', '.cookie', 'caches.', 'console.log', 'postMessage', 'POST',
                         'fetch(', 'XMLHttpRequest', 'sendBeacon', 'WebSocket', 'csrf', 'import(', 'http:', 'https:', "'//"):
                self.assertNotIn(word, script, (name, word))
        for word in ('url(', '@import', '//'):
            self.assertNotIn(word, CSS)

    def test_only_these_reads_are_called(self):
        named = {m.rstrip('.') for script in JS.values() for m in re.findall(r"'(erpnext_drive_integrations\.[\w.]+)'", script)}
        self.assertEqual(named, {BOARD + 'console_settings', HISTORY, MAP, PEOPLE})
        self.assertEqual(set(re.findall(r"CALLS \+ '(\w+)'", JS['settings'])), {'settings', 'impact'})
        self.assertEqual(sum(script.count('AC.call(') for script in JS.values()), 7)

    def test_the_one_way_to_a_change_is_the_key_phone_page_and_nothing_is_called_saved(self):
        everything = ''.join(JS.values())
        self.assertEqual(re.findall(r"'(/[\w-][^']*)'", everything), ['/admin-computer#'])
        self.assertIsNone(re.search(r"'[^']*\b(Saved|saved\.)[^']*'", everything))

    def test_colours_come_from_the_shell_and_sizes_are_as_agreed(self):
        self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,8}\b|rgb|hsl|opacity|(?<!-)color:(?!var)', CSS), [])
        for size in re.findall(r'font-size:([\d.]+)rem', CSS):
            self.assertGreaterEqual(float(size) * 16, 15)
        for rule in (r'\.av-chip\{[^}]*min-height:48px', r'\.av-choice\{[^}]*min-height:48px'):
            self.assertRegex(CSS, rule)

    def test_text_is_readable_on_every_ground_these_views_use(self):
        """The design's own colours (section 6 of its spec) for the pairs drawn here: light, dark, Outdoor."""
        looks = (dict(text='#11161e', muted='#3e4652', line='#7e7a6f', accent='#0d3b2e', surface='#ffffff', soft='#e3f1ec',
                      track='#eceae2', least=7),
                 dict(text='#f4f6fa', muted='#c3ccd9', line='#687385', accent='#7ee2c3', surface='#161b24', soft='#0b2a21',
                      track='#202736', least=7),
                 dict(text='#000000', muted='#14181f', line='#000000', accent='#003b2b', surface='#ffffff', soft='#d5f2e8',
                      track='#e6e6e0', least=10))

        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4) for w, c in zip((.2126, .7152, .0722), parts))

        def contrast(one, other):
            a, b = sorted((light(one), light(other)), reverse=True)
            return (a + .05) / (b + .05)
        for look in looks:
            for ink, ground in (('text', 'surface'), ('text', 'soft'), ('text', 'track'), ('muted', 'surface'),
                                ('muted', 'track'), ('muted', 'soft')):
                self.assertGreaterEqual(contrast(look[ink], look[ground]), look['least'], (ink, ground))
            for edge, ground in (('line', 'surface'), ('line', 'track'), ('accent', 'soft'), ('accent', 'surface')):
                self.assertGreaterEqual(contrast(look[edge], look[ground]), 3, (edge, ground))
        shell = HERE / 'console.css'
        if shell.exists():  # the same colours in the shell itself
            css = shell.read_text(encoding='utf-8')
            for name in ('text', 'muted', 'line', 'accent', 'surface', 'soft', 'track'):
                self.assertIn(f'--{name}:light-dark({looks[0][name]},{looks[1][name]})', css)
                self.assertIn(f'--{name}:{looks[2][name]}', css)

    @unittest.skipUnless((HERE / 'core.js').exists() and (APP / 'www/admin-console.html').exists(), 'the shell is not here yet')
    def test_the_shell_has_what_these_views_use(self):
        core, page = (HERE / 'core.js').read_text(encoding='utf-8'), (APP / 'www/admin-console.html').read_text(encoding='utf-8')
        given = set(re.findall(r'\w+', re.search(r'window\.AdminConsole = \{([^}]*)\}', core).group(1)))
        everything = ''.join(JS.values())
        self.assertLessEqual(set(re.findall(r'\bAC\.(\w+)', everything)), given)
        icons = set(re.findall(r"(?:icon|line|pill)\('([\w-]+)'", everything)) | {'check', 'lock', 'sites', 'company', 'role'}
        self.assertLessEqual(icons, set(re.findall(r'id="ac-i-([\w-]+)"', page)))
        order = [page.index(f'admin_console/{name}.js') for name in ('core',) + NAMES]
        self.assertEqual(order, sorted(order), 'settings.js gives the others what they share')


# The browser and the shell as far as the views use them. Setting HTML, storage and fetch do not exist here, so using one of
# them fails. The steps come from Python; after each one the view is written down.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [given, ...scripts] = process.argv.slice(1);
const {view, parts, answers, steps} = JSON.parse(given);
let focused = null, brought = null, look = '';
class Text { constructor(text) { this.text = String(text); } get textContent() { return this.text; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.parent = null; this.hidden = false; this.value = ''; this.className = ''; }
  append(...all) { for (const c of all) { const n = c instanceof Node || c instanceof Text ? c : new Text(c); n.parent = this; this.children.push(n); } }
  replaceChildren(...all) { for (const c of this.children) c.parent = null; this.children = []; this.append(...all); }
  get textContent() { return this.hidden ? '' : this.children.map((c) => c.textContent).join('|'); }
  set textContent(text) { this.replaceChildren(new Text(text)); }
  get firstChild() { return this.children[0] || null; }
  get isConnected() { return this === screen || Boolean(this.parent && this.parent.isConnected); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return name === 'href' ? this.href : this.attrs[name] ?? null; }
  removeAttribute(name) { delete this.attrs[name]; }
  toggleAttribute(name, on) { if (on) this.attrs[name] = ''; else delete this.attrs[name]; }
  focus() { focused = this; }
  scrollIntoView() { brought = this.textContent; }
  * all() { for (const c of this.children) if (c instanceof Node && !c.hidden) { yield c; yield* c.all(); } }
  querySelectorAll(what) { const [tag, name] = what.split('.'); return [...this.all()].filter((n) => n.tag === tag && (!name || n.className.split(' ').includes(name))); }
  querySelector(what) { return this.querySelectorAll(what)[0] || null; }
}
const screen = new Node('main'), views = {}, calls = [], waiting = [];
const el = (tag, props, ...children) => {
  const node = new Node(tag);
  for (const [k, v] of Object.entries(props || {})) if (k.includes('-')) node.setAttribute(k, v); else node[k] = v;
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
};
const icon = (name) => el('svg', {name}), line = (name, words) => el('p', {}, icon(name), words);
const button = (words, onclick) => el('button', {textContent: words, onclick});
const state = (box, kind, {words, again} = {}) => box.replaceChildren(el('div', {}, '[' + kind + '] ' + words), ...(again ? [button('Try again', again)] : []));
const AdminConsole = {look: () => look, el, icon, line, button, state, register: (name, v) => { views[name] = v; }, date: (t) => t, number: (n) => (typeof n === 'number' ? n.toLocaleString('en-IN') : 'Could not be read'),
  problem: (box, error, again) => state(box, error.code === 'not_allowed' ? 'refused' : 'failed', {words: error.message, again: error.code === 'not_allowed' ? null : again}),
  call: (method, args) => new Promise((done, stop) => {
    calls.push({method, args: args || {}});
    const queue = answers[method], answer = queue.length > 1 ? queue.shift() : queue[0];
    const give = () => (answer.code ? stop(Object.assign(new Error(answer.says), {code: answer.code})) : done(answer.late || answer));
    if (answer.late) waiting.push(give); else give();
  })};
const location = {href: ''};
const context = {window: {AdminConsole, scrollTo() {}}, location, matchMedia: () => ({matches: false}), setTimeout: (fn) => { setImmediate(fn); return fn; }, clearTimeout() {}, encodeURIComponent, URLSearchParams};
context.AdminConsole = AdminConsole;
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(setImmediate); };
(async () => {
  for (const script of scripts) vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
  const box = new Node('div'); screen.append(box);
  views[view].open(box, parts);
  await settle();
  const seen = [], find = (test) => { const n = [...box.all()].find(test); if (!n) throw new Error('not on the screen'); return n; };
  for (const [what, a, b] of [['look'], ...steps]) {
    if (what === 'press') find((n) => n.tag === 'button' && (n.textContent.split('|').pop() === a || n.attrs['aria-label'] === a)).onclick();
    if (what === 'type') { const n = find((x) => ['input', 'textarea'].includes(x.tag) && x.attrs['aria-label'] === a); n.value = b; if (n.oninput) n.oninput(); }
    if (what === 'tick') { const n = find((x) => x.tag === 'input' && x.type === 'checkbox' && x.value === a); n.checked = b; n.onchange({target: n}); }
    if (what === 'pick') find((x) => x.tag === 'input' && x.type === 'radio' && x.value === a).onchange();
    if (what === 'send') find((n) => n.tag === 'form').onsubmit({preventDefault() {}});
    if (what === 'as') look = a;
    if (what === 'route') views[view].change(box, a);
    if (what === 'arrive') waiting.splice(a, 1)[0]();
    await settle();
    const all = [...box.all()];
    seen.push({text: box.textContent, buttons: all.filter((n) => n.tag === 'button').map((n) => n.textContent.split('|').pop()),
      links: all.filter((n) => n.tag === 'a').map((n) => n.href), inputs: all.filter((n) => ['input', 'textarea'].includes(n.tag)).map((n) => n.type || n.tag),
      chosen: all.filter((n) => n.attrs['aria-current']).map((n) => n.href), focus: focused && focused.textContent, brought, went: location.href, unsaved: context.window.cloudUnsaved()});
  }
  process.stdout.write(JSON.stringify({seen, calls}));
})().catch((e) => { process.stderr.write(String(e.stack)); process.exit(1); });
"""


def setting(key, **more):
    return dict(dict(page='exceptions', key=key, label=key.title(), why=None, example=None, topic='checkins', value='15', default=7,
                     range='1 to 60', kind='number', choices=None, owner_only=False, changed=True, scope=None, applies=None), **more)


LATE = setting('late', label='Late <b>after</b>', why='minutes after the shift starts', example='15: from 07:15')
LOCK = setting('lock', label='Offline limit', value=None, default=12, topic='locking', owner_only=True, changed=False)
PARTS = setting('modules', page='app', label='Parts', topic=None, kind='choices', choices=['tasks', 'chat', 'mail'], value='mail\ntasks',
                default=['tasks'], range='tasks, chat, mail')
FOUND = {'version': 18, 'topics': [{'id': 'locking', 'title': 'Security and locking'}, {'id': 'checkins', 'title': 'Check-ins'}],
         'items': [LATE, LOCK, PARTS], 'problems': [], 'rollout': None}
TOUCHED = {'before': '15', 'after': '20', 'valid': True, 'message': None, 'who': {'count': 312, 'words': 'People', 'except_roles': None},
           'where': {'count': None, 'words': None}, 'applies': 'next_checkin', 'warning': None}
CHANGED = {'id': '1', 'at': '2026-12-21 14:22', 'scope': 'setting', 'title': 'Late after', 'before': '12', 'after': '15', 'by': 'Admin One',
           'reason': 'more <i>time</i>', 'source': 'Key phone', 'page': 'exceptions', 'key': 'late',
           'undo': {'page': 'exceptions', 'key': 'late', 'value': '12/a b'}}
BLOCKED = dict(CHANGED, id='2', scope='person', title='Block this person now', before=None, after=None, reason=None, undo=None)
PAST = {'items': [CHANGED, BLOCKED], 'next': None, 'gaps': [{'what': 'Site members', 'why': 'no change is written down'}]}
JOBS = {'groups': [{'id': 'alerts', 'title': 'Alerts', 'subtitle': '', 'jobs': [
    {'id': 'admin_alerts', 'title': 'Problems', 'note': 'n', 'where': 'page', 'url': '/admin-alerts', 'badge': None},
    {'id': 'person', 'title': 'This page', 'note': 'n', 'where': 'console', 'url': '/admin-console#/support', 'badge': None},
    {'id': 'odd', 'title': 'Odd', 'note': 'n', 'where': 'page', 'url': '//elsewhere.example', 'badge': None},
    {'id': 'screen', 'title': 'Screen help', 'note': 'n', 'where': 'not_ready', 'url': '/screen-help', 'badge': None}]}]}
PERSONS = {'count': 2, 'limit': 500, 'assignable': [], 'items': [
    {'full_name': 'Person <b>One</b>', 'enabled': True, 'roles': ['HR User'], 'admin': False, 'own': True},
    {'full_name': None, 'enabled': False, 'roles': [], 'admin': False, 'own': False}]}
REFUSED = {'code': 'not_allowed', 'says': 'Only the admin can do this.'}
FAILED = {'code': 'failed', 'says': 'The company system could not answer just now. Try again later.'}


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheViews(unittest.TestCase):
    def run_view(self, view, *steps, parts=(), **answers):
        given = {SETTINGS: [FOUND], IMPACT: [TOUCHED], HISTORY: [PAST], MAP: [JOBS], PEOPLE: [PERSONS]}
        given.update({{'settings': SETTINGS, 'impact': IMPACT, 'history': HISTORY, 'map': MAP, 'people': PEOPLE}[k]: list(v)
                      for k, v in answers.items()})
        done = subprocess.run(['node', '-e', HARNESS, json.dumps({'view': view, 'parts': list(parts), 'answers': given, 'steps': steps}),
                               *(str(HERE / f'{name}.js') for name in NAMES)],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = [(c['method'], c['args']) for c in out['calls']]
        return out['seen']

    def one(self, key, *steps, page='exceptions', **answers):
        return self.run_view('settings', *steps, parts=(page, key), **answers)

    def test_every_file_is_valid(self):
        for name in NAMES:
            done = subprocess.run(['node', '--check', str(HERE / f'{name}.js')], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_settings_by_topic_with_the_padlock_in_words(self):
        seen, = self.run_view('settings')
        at = [seen['text'].index(w) for w in ('Settings version 18', 'Security and locking', 'Offline limit', 'Owner only|Default (12)',
                                              'Check-ins', 'Late <b>after</b>', 'Phone app', 'mail, tasks')]
        self.assertEqual(at, sorted(at))
        self.assertIn('Pick an item on the left', seen['text'])
        self.assertEqual(self.calls, [(SETTINGS, {})])
        self.assertNotIn('phones have it', seen['text'])  # not known: not shown

    def test_what_a_setting_counts_for_is_marked_only_when_the_settings_differ(self):
        same = dict(FOUND, items=[dict(i, scope='company') for i in FOUND['items']])
        for found in (FOUND, same):
            seen = self.one('late', settings=[found])[0]['text']
            for words in ('One site only', 'All sites', 'By role'):
                self.assertNotIn(words, seen)
        roles = dict(FOUND, items=[dict(LATE, scope='company'), dict(LOCK, scope='role')])
        seen, = self.run_view('settings', settings=[roles])
        self.assertTrue('All sites' in seen['text'] and 'By role' in seen['text'] and 'One site only' not in seen['text'])

    def test_the_rollout_the_problems_and_the_site_filter_only_when_the_server_sends_them(self):
        found = dict(FOUND, rollout={'version': 18, 'with_it': 42, 'total': 58}, problems=[{'message': 'Out of <range>'}],
                     items=[dict(LATE, scope='company'), dict(LOCK, scope='site')])
        seen = self.run_view('settings', ('press', 'One site only (1)'), settings=[found])
        for words in ('Settings version 18 · 42 of 58 phones have it', '16 phones not yet', 'Out of <range>', 'All sites'):
            self.assertIn(words, seen[0]['text'])
        self.assertEqual([('Offline limit' in s['text'], 'Late <b>' in s['text']) for s in seen], [(True, True), (True, False)])

    def test_search_and_filters(self):
        for word in ('SHIFT', '07:15', 'late'):
            seen = self.run_view('settings', ('type', 'Search the settings', word))[-1]
            self.assertTrue('Late <b>' in seen['text'] and 'Offline limit' not in seen['text'], word)
        seen = self.run_view('settings', ('press', 'Owner only (1)'), ('press', 'Changed (2)'))
        self.assertNotIn('Late <b>', seen[1]['text'])
        self.assertIn('[empty] No setting found.', seen[2]['text'])

    def test_one_setting_says_what_is_known_and_leaves_the_rest_out(self):
        seen, = self.one('late')
        for words in ('minutes after the shift starts', 'Example: 15: from 07:15', 'What happens if you change this', 'Who: People (312)',
                      'Counts for new check-ins. Check-ins already open keep 15.', 'Allowed: 1 to 60', 'Default: 7', CHANGE,
                      '12 -> 15', 'more <i>time</i>'):
            self.assertIn(words, seen['text'])
        self.assertNotIn('Where:', seen['text'])
        self.assertEqual(seen['chosen'], ['#/settings/exceptions/late'])
        self.assertIn((HISTORY, {'scope': 'setting', 'ref': 'exceptions.late'}), self.calls)
        bare, = self.one('late', settings=[dict(FOUND, items=[dict(LATE, why=None, example=None)])], impact=[
            dict(TOUCHED, who={'count': None}, applies=None)])
        for words in ('Example', 'Who:', 'Where:'):
            self.assertNotIn(words, bare['text'])

    def test_a_missing_number_never_reads_as_nobody(self):
        """The card always stands there. What is not known is said, for a plain and for an owner-only setting."""
        nothing = dict(TOUCHED, who={'count': None, 'words': None, 'except_roles': None}, applies=None)
        card = 'What happens if you change this|'
        for key in ('late', 'lock'):
            seen, = self.one(key, impact=[nothing])
            self.assertIn(card + UNCOUNTED + '|' + WHEN_UNKNOWN + '|', seen['text'].replace('||', '|'), key)
        sites = dict(nothing, where={'count': 3, 'words': 'Every active site'}, applies='now')
        seen, = self.one('late', impact=[sites])
        self.assertIn(card + 'Where: Every active site (3)|' + UNCOUNTED + '|Works from now.', seen['text'].replace('||', '|'))
        self.assertNotIn(WHEN_UNKNOWN, seen['text'])
        seen, = self.one('late', impact=[dict(sites, where={'count': None, 'words': 'Could not be read'})])
        self.assertIn('Where: Could not be read', seen['text'])
        self.assertNotIn('(0)', seen['text'])
        seen, = self.one('late')
        self.assertIn('Who: People (312)', seen['text'])
        self.assertNotIn(UNCOUNTED, seen['text'])
        seen, = self.one('late', impact=[dict(TOUCHED, who=dict(TOUCHED['who'], count=0))])
        self.assertIn('Who: People (0)', seen['text'], 'a count of 0 the server gave is a number')

    def test_an_owner_only_setting_has_no_editor_and_no_button(self):
        seen, = self.one('lock')
        self.assertIn(OWNER_ONLY + '|You can read it and its history here.', seen['text'])
        self.assertEqual((seen['inputs'], CHANGE in seen['text']), (['search'], False))
        self.assertFalse([link for link in seen['links'] if 'admin-computer#exceptions/lock' in link])

    def test_a_number_goes_up_and_down_and_only_opens_the_key_phone_page(self):
        seen = self.one('late', ('press', CHANGE), ('press', 'More'), ('press', 'Less'), ('press', 'Less'), ('press', CHANGE),
                        impact=[TOUCHED, dict(TOUCHED, after='16'), dict(TOUCHED, after='15'), dict(TOUCHED, after='14')])
        self.assertIn(SAME, seen[1]['text'])
        self.assertEqual(seen[1]['went'], '')
        self.assertIn('After|16', seen[2]['text'])
        self.assertNotIn(SAME, seen[2]['text'])
        self.assertEqual(seen[-1]['went'], '/admin-computer#exceptions/late/14')
        self.assertEqual([a['value'] for m, a in self.calls if m == IMPACT], ['15', '16', '15', '14'])

    def test_a_new_value_counts_as_unsaved_for_the_desk(self):
        # P198: the Desk's question before signing out; not a search, not the value that is there, not a setting that was left
        seen = self.one('late', ('type', 'Search the settings', 'photo'), ('type', 'Search the settings', ''), ('press', 'More'), ('press', 'Less'),
                        ('type', 'Late <b>after</b>', '9'), ('route', []))
        self.assertEqual([s['unsaved'] for s in seen], [False, False, False, True, False, True, False])

    def test_a_value_the_server_refuses_goes_nowhere_and_says_why(self):
        seen = self.one('late', ('type', 'Late <b>after</b>', '99'), ('press', CHANGE),
                        impact=[TOUCHED, dict(TOUCHED, valid=False, message='From 1 to 60 <only>.', after=None)])
        self.assertIn('From 1 to 60 <only>.', seen[1]['text'])
        self.assertEqual(seen[2]['went'], '')

    def test_yes_no_and_a_list_keep_their_own_form(self):
        switch = setting('switch', kind='yes_no', value='yes', default='no', range='yes or no')
        seen = self.one('switch', ('pick', 'no'), ('press', CHANGE), settings=[dict(FOUND, items=[switch])], impact=[
            TOUCHED, dict(TOUCHED, after='no')])
        self.assertIn('Now|Yes', seen[0]['text'])
        self.assertIn('After|No', seen[1]['text'])
        self.assertEqual(seen[2]['went'], '/admin-computer#exceptions/switch/no')
        seen = self.one('modules', ('tick', 'chat', True), ('press', CHANGE), page='app', impact=[
            TOUCHED, dict(TOUCHED, after='mail\ntasks\nchat')])
        self.assertEqual(seen[2]['went'], '/admin-computer#app/modules/mail%0Atasks%0Achat')  # the stored order stays

    def test_an_answer_about_an_older_value_is_dropped(self):
        late = {'late': dict(TOUCHED, after='16', warning='About 16')}
        seen = self.one('late', ('press', 'More'), ('press', 'More'), ('arrive', 0),
                        impact=[TOUCHED, late, dict(TOUCHED, after='17', warning='About 17')])
        self.assertIn('After|17', seen[-1]['text'])
        self.assertIn('About 17', seen[-1]['text'])
        self.assertNotIn('About 16', seen[-1]['text'])

    def test_an_answer_for_a_setting_that_was_left_draws_nothing(self):
        seen = self.one('late', ('route', ['exceptions', 'lock']), ('arrive', 0),
                        impact=[{'late': dict(TOUCHED, warning='About late')}, TOUCHED])
        self.assertNotIn('About late', seen[-1]['text'])
        self.assertEqual((seen[-1]['chosen'], seen[-1]['focus']), (['#/settings/exceptions/lock'], 'Offline limit'))
        self.assertEqual([m for m, _ in self.calls].count(SETTINGS), 1)  # the list stays

    def test_a_part_that_failed_says_so_and_the_rest_stays(self):
        seen = self.one('late', ('press', 'Try again'), impact=[FAILED, TOUCHED])
        self.assertIn('[failed] ' + FAILED['says'], seen[0]['text'])
        self.assertIn(CHANGE, seen[0]['text'])
        self.assertIn('12 -> 15', seen[0]['text'])
        self.assertIn('Who: People (312)', seen[1]['text'])

    def test_a_refusal_shows_the_servers_sentence_and_nothing_else(self):
        for view, call in (('settings', 'settings'), ('people', 'people'), ('history', 'history'), ('support', 'map')):
            seen, = self.run_view(view, **{call: [REFUSED]})
            self.assertIn('[refused] ' + REFUSED['says'], seen['text'])
            self.assertNotIn('Try again', seen['buttons'])

    def test_an_unknown_setting_is_said_and_the_list_is_there(self):
        seen, = self.one('nothing')
        self.assertIn('This setting was not found.', seen['text'])
        self.assertIn('Late <b>after</b>', seen['text'])

    def test_an_address_with_a_topic_alone_opens_that_topic(self):
        seen = self.run_view('settings', ('press', ''), parts=('checkins',))  # a topic's button ends with its arrow
        self.assertNotIn('This setting was not found.', seen[0]['text'])
        self.assertEqual((seen[0]['brought'], seen[0]['chosen']), ('Check-ins', []))
        self.assertEqual(seen[1]['brought'], 'Security and locking')
        self.assertIn('This setting was not found.', self.run_view('settings', parts=('nothing',))[0]['text'])

    def test_a_large_number_is_grouped_to_read_but_goes_on_as_it_is(self):
        big = setting('most_hours', value='150000', default=7)
        seen = self.one('most_hours', ('press', 'More'), ('press', CHANGE), settings=[dict(FOUND, items=[big])],
                        impact=[TOUCHED, dict(TOUCHED, after='150001')])
        for words in ('Now|1,50,000', 'Check-ins already open keep 1,50,000 hours.'):
            self.assertIn(words, seen[0]['text'])
        self.assertEqual([a['value'] for m, a in self.calls if m == IMPACT], ['150000', '150001'])
        self.assertEqual(seen[2]['went'], '/admin-computer#exceptions/most_hours/150001')

    def test_the_look_goes_along_and_older_changes_of_a_setting_are_not_denied(self):
        seen = self.one('late', ('press', 'More'), ('as', 'dark'), ('press', CHANGE), impact=[TOUCHED, dict(TOUCHED, after='16')],
                        history=[dict(PAST, items=[], next='c1')])
        self.assertEqual(seen[-1]['went'], '/admin-computer#exceptions/late/16/dark')
        self.assertIn('No change found among the newest ones. There may be older ones.', seen[0]['text'])

    def test_the_history_with_change_back_only_where_the_server_offers_it(self):
        seen = self.run_view('history', ('press', 'People'), ('type', 'Search the history', ' block '), ('send',))
        self.assertIn('2026-12-21 14:22|', seen[0]['text'])
        self.assertIn('Late after|12 -> 15|By Admin One · more <i>time</i>', seen[0]['text'])
        self.assertIn('Block this person now|By Admin One', seen[0]['text'])
        self.assertIn('These keep no change history of their own|Site members|: no change is written down', seen[0]['text'])
        self.assertEqual(seen[0]['links'], ['/admin-computer#exceptions/late/12%2Fa%20b'])
        self.assertEqual([a for _, a in self.calls], [{'scope': 'all'}, {'scope': 'person'}, {'scope': 'person', 'search': 'block'}])

    def test_older_changes_come_after_the_newer_ones(self):
        seen = self.run_view('history', ('press', 'Show older changes'), history=[dict(PAST, items=[CHANGED], next='c1'), dict(PAST, items=[BLOCKED])])
        self.assertNotIn('Block this', seen[0]['text'])
        self.assertLess(seen[1]['text'].index('Late after'), seen[1]['text'].index('Block this'))
        self.assertEqual((self.calls[1][1], seen[1]['text'].count('Site members')), ({'scope': 'all', 'cursor': 'c1'}, 1))
        self.assertNotIn('Show older changes', seen[1]['buttons'])

    def test_an_empty_page_with_older_ones_after_it(self):
        seen = self.run_view('history', ('press', 'Show older changes'), history=[dict(PAST, items=[], next='c1'), dict(PAST, items=[BLOCKED])])
        self.assertIn('[empty] No change found among the newest ones. There may be older ones.', seen[0]['text'])
        self.assertIn('Block this', seen[1]['text'])
        self.assertNotIn('No change found.', seen[1]['text'])

    def test_the_history_of_one_setting(self):
        seen, = self.run_view('history', parts=('exceptions', 'late'))
        self.assertEqual(self.calls, [(HISTORY, {'scope': 'setting', 'ref': 'exceptions.late'})])
        self.assertEqual(seen['links'][:2], ['#/settings/exceptions/late', '#/history'])

    def test_the_people_are_text_without_sign_in_names_or_buttons(self):
        seen = self.run_view('people', ('type', 'Search by name', 'one'), ('send',), people=[PERSONS, dict(PERSONS, items=[], count=0)])
        self.assertIn('Person <b>One</b>|Roles: HR User. This is you|', seen[0]['text'])
        self.assertIn('Name not known|No roles', seen[0]['text'])
        self.assertIn('do this in the app on your key phone', seen[0]['text'])
        self.assertNotIn('@', seen[0]['text'])
        self.assertEqual((seen[0]['buttons'], seen[0]['links']), (['Search'], []))
        self.assertIn('[empty] Nobody found.', seen[2]['text'])
        self.assertEqual(self.calls[1], (PEOPLE, {'list_name': 'people', 'search': 'one'}))

    def test_support_links_only_what_the_server_opens_and_what_is_ready(self):
        seen, = self.run_view('support')
        self.assertEqual((seen['links'], seen['buttons']), (['/admin-alerts'], []))
        self.assertRegex(seen['text'], r'Screen help\|n\|+Not ready yet')
        self.assertNotIn('This page', seen['text'])
        none, = self.run_view('support', map=[{'groups': []}])
        self.assertIn('[empty] Your roles do not open any support page. Ask an admin if you need one.', none['text'])


if __name__ == '__main__':
    unittest.main()
