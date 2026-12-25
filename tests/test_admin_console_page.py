"""The admin console's page: who gets it, what its files may hold, its looks, and its shell and first view run in Node with a
small stand-in for the browser and the server.

These checks fail if anybody but an administrator gets more than the refusal; if another site may frame the page or it may
load something from elsewhere; if a server text could become HTML; if a colour pair is harder to read than agreed, a text
smaller than 15 px or a target smaller than 48 px; if a count that could not be read is shown as nothing waiting; if a job
done on the key phone gets a link; or if the page stays readable after 5 minutes without use.
"""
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
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'
OWN = APP / 'public/admin_console'
HTML = (APP / 'www/admin-console.html').read_text(encoding='utf-8')
CSS = (OWN / 'console.css').read_text(encoding='utf-8')
CORE, HOME = ((OWN / name).read_text(encoding='utf-8') for name in ('core.js', 'home.js'))
NOT_ADMIN = 'Only the admin can do this.'
HIDDEN = 'Hidden, because nobody used this page for 5 minutes.'


class ThePage(unittest.TestCase):
    def context(self, user, allowed, values=True):
        self.headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        frappe = types.ModuleType('frappe')
        frappe._ = lambda text: text
        frappe.Redirect = self.redirect = type('Redirect', (Exception,), {})
        frappe.session = types.SimpleNamespace(user=user)
        frappe.local = types.SimpleNamespace(response_headers=self.headers, flags=self.flags)
        frappe.sessions = types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1')
        board = types.ModuleType('erpnext_drive_integrations.admin_board.api')
        board.allowed, board.refusal, board.may_read_values = lambda: allowed, lambda: NOT_ADMIN, lambda: values
        package = types.ModuleType('erpnext_drive_integrations.admin_board')
        package.api = board
        space = {'__name__': 'admin_console'}
        with mock.patch.dict(sys.modules, {'frappe': frappe, package.__name__: package, board.__name__: board}):
            exec(compile((APP / 'www/admin_console.py').read_text(encoding='utf-8'), 'admin_console.py', 'exec'), space)
            self.assertEqual(space['no_cache'], 1)
            context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None)
            try:
                return space['get_context'](context)
            finally:
                self.assertEqual(list(self.headers), ['Content-Security-Policy'], 'on the refusal and the redirect too')

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest', False)
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Fadmin-console')

    def test_anybody_else_gets_the_refusal_and_no_token(self):
        context = self.context('worker@example.com', False)
        self.assertEqual((context.refusal, context.http_status_code, context.csrf_token), (NOT_ADMIN, 403, None))

    def test_the_admin_gets_the_page_which_is_never_kept(self):
        context = self.context('admin@example.com', True)
        self.assertEqual((context.refusal, context.http_status_code, context.csrf_token, context.no_cache),
                         (None, None, 'csrf-1', 1))
        rules = dict(part.strip().split(' ', 1) for part in self.headers['Content-Security-Policy'].split(';'))
        self.assertEqual(rules, {'default-src': "'none'", 'script-src': "'self'", 'style-src': "'self'", 'img-src': "'self' data:",
                                 'connect-src': "'self'", 'frame-ancestors': "'self'", 'base-uri': "'none'",
                                 'form-action': "'self'"})

    def test_who_is_never_let_into_the_values_is_not_offered_them(self):
        self.assertEqual(self.context('admin@example.com', True).closed_views, '')
        self.assertEqual(self.context('watcher@example.com', True, values=False).closed_views, 'settings people history')
        self.assertIn('data-closed="{{ closed_views|e }}"', HTML)

    def test_what_the_two_pages_hold(self):
        refused, admin = [re.sub(r'\{% if refusal %\}(.*?)\{% else %\}(.*?)\{% endif %\}', lambda m: m.group(n), re.sub(
            r'\{% if not refusal %\}(.*?)\{% endif %\}', lambda m: '' if n == 1 else m.group(1), HTML, flags=re.S),
            flags=re.S) for n in (1, 2)]
        self.assertNotIn('{%', refused + admin)
        for word in ('admin_console/core.js', 'csrf', 'ac-main"', 'ac-look"'):
            self.assertIn(word, admin)
            self.assertNotIn(word, refused)
        self.assertIn('{{ refusal|e }}', refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')


class TheFiles(unittest.TestCase):
    def test_nothing_is_written_as_html_kept_or_logged(self):
        for word in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write', 'DOMParser', 'srcdoc', 'eval(',
                     'new Function', '.setItem', 'sessionStorage', 'indexedDB', 'document.cookie', 'caches.', 'console.log',
                     'postMessage', "method: 'POST'"):
            self.assertNotIn(word, CORE + HOME + HTML, word)
        self.assertEqual((CORE + HOME).count('localStorage'), 1, 'only the look chosen on the Desk is read')

    def test_nothing_the_page_rules_would_block(self):
        self.assertEqual(re.findall(r'<style|\sstyle=|\son\w+=|javascript:', HTML), [])
        self.assertEqual([tag for tag in re.findall(r'<script[^>]*>', HTML) if ' src="' not in tag or ' defer' not in tag], [])
        self.assertNotIn('cssText', CORE + HOME)
        self.assertNotRegex(CORE + HOME, r"createElement\('style'\)|el\('(?:style|script|iframe)'|\bstyle:")

    def test_nothing_comes_from_another_place(self):
        for text in (CORE, HOME, CSS, HTML):
            self.assertEqual(re.findall(r'(?:https?:)?//[\w.-]+\.\w+[^\s\'"]*', text.replace('http://www.w3.org/2000/svg', '')), [])
        for address in re.findall(r'(?:src|href)="([^"]+)"', HTML):
            self.assertRegex(address, r'^(/assets/erpnext_drive_integrations/|#ac-i-)')
        self.assertNotRegex(CSS, r'url\(|@import')

    def test_the_scripts_in_their_order_and_there(self):
        names = re.findall(r'admin_console/(\w+)\.js\?v=\d+"', HTML)
        self.assertEqual(names, ['core', 'home', 'settings', 'people', 'history', 'support'])
        if not (OWN / 'support.js').exists():
            self.skipTest('the other views are built on their own branch')
        for address in re.findall(r'(?:src|href)="/assets/erpnext_drive_integrations/([^"?]+)', HTML):
            self.assertTrue((APP / 'public' / address).is_file(), address)

    def test_every_picture_used_is_drawn_once_in_the_page(self):
        drawn = re.findall(r'<symbol id="ac-i-(\w+)"', HTML)
        self.assertEqual(len(drawn), len(set(drawn)))
        used = set(re.findall(r"\b(?:icon|line|pill)\('(\w+)'", CORE + HOME)) | set(re.findall(r'#ac-i-(\w+)"', HTML))
        used |= {name for name in re.findall(r"^\s+\w+: \['(\w+)', '", HOME, re.M)}
        used |= set(re.findall(r"\w+: \['(\w+)', '(?:ac-\w+)?'\]", CORE))
        used |= {'problem', 'people', 'sites', 'approvals', 'phones', 'faces', 'settings', 'alerts', 'history'}  # the groups' own
        self.assertLessEqual(used, set(drawn))


class TheLooks(unittest.TestCase):
    """Computed from the stylesheet itself, for every pair it draws."""
    PAIRS = [('text', ground) for ground in ('ground', 'surface', 'nav', 'soft', 'track')]
    PAIRS += [('muted', ground) for ground in ('ground', 'surface', 'nav', 'soft', 'track')]
    PAIRS += [('accent', 'surface'), ('accent', 'soft'), ('accent', 'ground'), ('on-accent', 'accent')]
    PAIRS += [(tone, ground) for tone in ('ok', 'warn', 'bad') for ground in (tone + '-soft', 'surface', 'ground')]
    EDGES = [('line', ground) for ground in ('ground', 'surface', 'nav', 'soft', 'track')]
    EDGES += [('accent', ground) for ground in ('ground', 'surface', 'nav', 'soft')] + [('warn', 'ground'), ('warn', 'warn-soft')]

    @staticmethod
    def contrast(one, other):
        def light(colour):
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4) for w, c in zip((.2126, .7152, .0722), parts))
        a, b = sorted((light(one), light(other)), reverse=True)
        return (a + .05) / (b + .05)

    def looks(self):
        pairs = {name: pair for name, *pair in re.findall(r'--([\w-]+):light-dark\((#\w{6}),(#\w{6})\)', CSS)}
        outdoor = dict(re.findall(r'--([\w-]+):(#\w{6})', re.search(r'data-look=outdoor\]\{color-scheme.*?\}', CSS, re.S).group()))
        self.assertEqual(set(pairs), set(outdoor), 'every colour has its Outdoor value')
        return {'light': {n: p[0] for n, p in pairs.items()}, 'dark': {n: p[1] for n, p in pairs.items()}, 'outdoor': outdoor}

    def test_text_and_edges_in_the_three_looks(self):
        for look, colours in self.looks().items():
            for text, ground in self.PAIRS:
                self.assertGreaterEqual(self.contrast(colours[text], colours[ground]), 10 if look == 'outdoor' else 7, (look, text, ground))
            for edge, ground in self.EDGES:
                self.assertGreaterEqual(self.contrast(colours[edge], colours[ground]), 3, (look, edge, ground))

    def test_only_those_colours_are_used(self):
        rules = CSS[CSS.index('*{box-sizing'):]
        marker = rules.index('#cloud-test-marker{')
        self.assertEqual(re.findall(r'#[0-9a-f]{3,8}\b|rgba?\(', rules[:marker]), [])
        self.assertGreaterEqual(self.contrast('#ffffff', '#683400'), 7, 'the test mark')
        colours = {name for pair in self.PAIRS + self.EDGES for name in pair}
        self.assertLessEqual(set(re.findall(r'var\(--([\w-]+)\)', rules)) - {'edge'}, colours)
        self.assertNotIn('opacity:.', rules, 'nothing is made pale')

    def test_sizes(self):
        sizes = re.findall(r'(?:font-size:|font:(?:\d+ )?)([\d.]+)(rem|px)', CSS)
        self.assertGreater(len(sizes), 6)
        for size, unit in sizes:
            self.assertGreaterEqual(float(size) * (16 if unit == 'rem' else 1), 15, size + unit)
        self.assertRegex(CSS, r'\.ac-button,select,input,textarea\{min-height:48px')
        self.assertRegex(CSS, r'\.ac-button\{[^}]*min-width:48px')
        self.assertRegex(CSS, r'#ac-nav a\{[^}]*min-height:48px;min-width:48px')
        self.assertRegex(CSS, r'\.ac-row\{[^}]*min-height:60px')
        self.assertIn(':focus-visible{outline:3px solid', CSS)
        self.assertRegex(CSS, r'@media \(min-width:840px\)\{[^@]*minmax\(0,2fr\) minmax\(0,3fr\)')

    def test_motion_only_where_it_is_wanted(self):
        calm = re.search(r'@media \(prefers-reduced-motion:no-preference\)\{\n(.*?)\n\}', CSS, re.S).group(1)
        for rule in calm.splitlines():
            self.assertTrue(rule.strip().startswith(':root:not([data-look=outdoor]) '), rule)
        self.assertNotRegex(CSS.replace(calm, ''), r'animation:|transition:')


# The browser as far as the two scripts use it. Setting HTML does not exist here, so using it fails.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [core, home, given] = process.argv.slice(1);
const {answers, steps, hash, closed} = JSON.parse(given);
class Text { constructor(text) { this.text = String(text); } get textContent() { return this.text; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.hidden = false; this.value = ''; this.className = ''; this.up = null; this.heard = {};
    this.classList = {add: (name) => { this.className += ' ' + name; }}; }
  append(...all) { for (const c of all.map((c) => (c instanceof Node || c instanceof Text ? c : new Text(c)))) { c.up = this; this.children.push(c); } }
  replaceChildren(...all) { for (const c of this.children) c.up = null; this.children = []; this.append(...all); }
  get firstChild() { return this.children[0]; }
  get textContent() { return this.children.map((c) => (c.hidden ? '' : c.textContent)).join(''); }
  set textContent(text) { this.replaceChildren(new Text(text)); }
  get isConnected() { let at = this; while (at.up) at = at.up; return Object.values(fixed).includes(at); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return this.attrs[name] ?? this[name] ?? null; }
  removeAttribute(name) { delete this.attrs[name]; }
  toggleAttribute(name, on) { if (on) this.attrs[name] = ''; else delete this.attrs[name]; }
  addEventListener(kind, fn) { this.heard[kind] = fn; }
  focus() {}
  * all() { for (const c of this.children) if (c instanceof Node) { yield c; yield* c.all(); } }
  querySelectorAll(what) { const [tag, name] = what.split('.'); return [...this.all()].filter((n) => (!tag || n.tag === tag) && (!name || n.className.split(' ').includes(name))); }
  querySelector(what) { return this.querySelectorAll(what)[0] || null; }
}
let now = 1e12, ticker = null, later = [];
const heard = {}, calls = [];
const fixed = Object.fromEntries(['main', 'note', 'nav', 'look', 'title'].map((n) => ['ac-' + n, new Node(n)]));
fixed['ac-nav'].setAttribute('data-closed', closed || '');
const main = fixed['ac-main'], root = new Node('html'), location = {hash};
const window = {scrollTo() {}}; window.top = window;
const document = {createElement: (t) => new Node(t), createElementNS: (n, t) => new Node(t), getElementById: (id) => fixed[id] || null,
  documentElement: root, visibilityState: 'visible', querySelector: () => ({content: 'csrf-1'}),
  querySelectorAll: () => fixed['ac-nav'].querySelectorAll('a'), addEventListener: (kind, fn) => { heard[kind] = fn; }, removeEventListener() {}};
const real = Date;
const context = {window, document, location, URLSearchParams, matchMedia: () => ({matches: false}), AbortSignal: {timeout: () => null},
  Date: Object.assign(function () {}, {now: () => now, parse: real.parse}), localStorage: {getItem: () => null},
  addEventListener: (kind, fn) => { heard[kind] = fn; }, setInterval: (fn) => { ticker = fn; }, setTimeout: (fn, ms) => { later.push([now + ms, fn]); },
  fetch: async (url, options) => {
    const name = url.split('admin_board.console.')[1];
    calls.push([options.method || 'GET', name]);
    const queue = answers[name], answer = queue.length > 1 ? queue.shift() : queue[0];
    if (answer === 'offline') throw new TypeError('no connection');
    const status = answer.status || 200;
    return {ok: status === 200, status, json: async () => { if (answer.html) throw new SyntaxError('html');
      return status === 200 ? {message: answer} : {code: answer.code, _server_messages: answer.says && JSON.stringify([JSON.stringify({message: answer.says})])}; }};
  }};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(setImmediate); };
(async () => {
  vm.createContext(context);
  for (const file of [core, home]) vm.runInContext(fs.readFileSync(file, 'utf8'), context);
  heard.DOMContentLoaded();
  await settle();
  const seen = [];
  for (const [what, a] of [['look'], ...steps]) {
    if (what === 'go') { location.hash = a; heard.hashchange(); }
    if (what === 'press') [...main.all()].find((n) => n.tag === 'button' && n.textContent === a).onclick();
    if (what === 'type') { const field = [...main.all()].find((n) => n.tag === 'input'); field.value = a; field.heard.input(); }
    if (what === 'move') heard.pointermove();
    if (what === 'wait') for (let s = 0; s < a; s++) { now += 1000; ticker(); const due = later.filter(([at]) => at <= now); later = later.filter(([at]) => at > now); due.forEach(([, fn]) => fn()); await settle(); }
    await settle();
    const pane = (name) => { const n = main.querySelector('.' + name); return n ? n.textContent : null; };
    seen.push({all: main.textContent, list: pane('ac-list'), detail: pane('ac-detail'), note: fixed['ac-note'].textContent, title: fixed['ac-title'].textContent,
      rows: main.querySelectorAll('.ac-row').filter((n) => { for (let at = n; at; at = at.up) if (at.hidden) return false; return true; }).map((n) => [n.tag, n.href || null, n.textContent]),
      listed: main.querySelector('.ac-list') ? main.querySelector('.ac-list').querySelectorAll('.ac-row').filter((n) => { for (let at = n; at; at = at.up) if (at.hidden) return false; return true; }).map((n) => n.textContent) : [],
      pictures: main.querySelectorAll('.ac-row').map((n) => [n.textContent, [...n.all()].filter((x) => x.tag === 'use').map((x) => x.attrs.href)[0]]),
      links: [...main.all()].filter((n) => n.tag === 'a').map((n) => [n.textContent, n.href]),
      buttons: [...main.all()].filter((n) => n.tag === 'button').map((n) => n.textContent), calls: calls.length});
  }
  console.log(JSON.stringify({seen, calls, nav: fixed['ac-nav'].children.map((n) => [n.href, n.textContent])}));
  process.exit(0);
})().catch((e) => { process.stderr.write(String(e.stack)); process.exit(1); });
"""


def queue(id, title, count, oldest=None, critical=None, job=None, state='ok'):
    return {'id': id, 'title': title, 'count': count, 'oldest': oldest, 'critical': critical, 'job': job or id, 'state': state}


def job(id, title, where, url=None, badge=None, note='note'):
    return {'id': id, 'title': title, 'note': note, 'where': where, 'url': url, 'badge': badge}


AT = '2026-12-24 14:22:10'
NEEDS = {'read_at': AT, 'failed': ['odd'], 'queues': [
    queue('phones', 'New phones waiting', 3, '2026-12-23 19:10:00'), queue('alerts', 'Problems for the admin', 1200, '2026-12-22 09:00:00', 1),
    queue('odd', 'Settings that need a look', None, state='failed'), queue('sticks', 'Office computer sticks waiting', 0)]}
MAP = {'groups': [
    {'id': 'people', 'title': 'People and roles', 'subtitle': 'Who <b>may</b>', 'jobs': [
        job('phones', 'New phones', 'key_phone', '/never-shown'), job('list', 'People', 'console', '#/people')]},
    {'id': 'alerts', 'title': 'Alerts and support', 'subtitle': 'Problems', 'jobs': [
        job('alerts', 'Problems for the admin', 'page', '/admin-alerts'), job('help', 'Screen help', 'not_ready', note='Not built.', badge='Waiting for the owner'),
        job('bad', 'Elsewhere', 'page', '//other.example'), job('bad2', 'Script', 'desk', 'javascript:x()')]}]}


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScripts(unittest.TestCase):
    def run_page(self, steps=(), needs=(NEEDS,), jobs=(MAP,), hash='', closed=''):
        given = {'answers': {'needs_you': list(needs), 'job_map': list(jobs)}, 'steps': list(steps), 'hash': hash, 'closed': closed}
        done = subprocess.run(['node', '-e', HARNESS, str(OWN / 'core.js'), str(OWN / 'home.js'), json.dumps(given)],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        self.out = json.loads(done.stdout)
        for screen in self.out['seen']:
            for field in ('list', 'detail', 'all'):
                screen[field] = (screen[field] or '').replace('\u00a0', ' ')
        return self.out['seen']

    def test_what_waits_longest_comes_first_and_a_failed_count_is_never_nothing(self):
        seen = self.run_page()[0]
        text = seen['list']
        order = ['Problems for the admin1,200 waiting · 1 critical · oldest 2 d', 'New phones waiting3 waiting · oldest 19 h',
                 'Settings that need a lookCould not be readTry again', 'Office computer sticks waitingNone waiting',
                 'As of 24-Dec-26 14:22', 'All admin jobs']
        places = [text.index(words) for words in order]
        self.assertEqual(places, sorted(places))
        self.assertNotIn('Nothing waits for you.', text)
        self.assertEqual({method for method, _name in self.out['calls']}, {'GET'})

    def test_nothing_waits_only_when_every_count_was_read(self):
        none = dict(NEEDS, failed=[], queues=[queue('a', 'One', 0), queue('b', 'Two', 0)])
        self.assertIn('Nothing waits for you.', self.run_page(needs=[none])[0]['list'])
        unread = dict(none, queues=[queue('a', 'One', 0), dict(queue('b', 'Two', None), state='failed')])
        seen = self.run_page(needs=[unread])[0]['list']
        self.assertNotIn('Nothing waits for you.', seen)
        self.assertIn('TwoCould not be read', seen)
        # Not set up here, or not for this person: not shown, and no failure.
        kept = dict(none, queues=[queue('a', 'One', 0), queue('b', 'Two', None)])
        seen = self.run_page(needs=[kept])[0]['list']
        self.assertIn('Nothing waits for you.', seen)
        self.assertNotIn('Two', seen)
        seen = self.run_page(needs=[dict(none, queues=[queue('b', 'Two', None)])])[0]['list']
        self.assertNotIn('Nothing waits for you.', seen)
        self.assertIn('Your roles do not show you any waiting list here.', seen)

    def test_a_view_closed_for_this_person_is_not_in_the_bar(self):
        self.run_page(closed='settings home history')
        self.assertEqual(self.out['nav'], [])

    def test_searching_when_the_jobs_could_not_be_read_says_so(self):
        seen = self.run_page([('type', 'phone')], jobs=[{'status': 500}])[1]
        self.assertNotIn('Reading', seen['list'])
        self.assertIn('Try again', seen['list'])

    def test_read_again_after_a_failure(self):
        fixed = dict(NEEDS, failed=[], queues=[queue('odd', 'Settings that need a look', 2, AT)])
        seen = self.run_page([('press', 'Try again')], needs=[NEEDS, fixed])
        self.assertIn('Settings that need a look2 waiting · oldest 0 min', seen[1]['list'])

    def test_only_a_job_of_this_computer_gets_a_link(self):
        seen = self.run_page([('go', '#/home/people/phones'), ('go', '#/home/alerts')])
        rows = {row[2]: row[:2] for screen in seen[1:] for row in screen['rows']}
        self.assertEqual(rows['New phonesnoteOnly on your key phone'], ['div', None])
        self.assertEqual(rows['PeoplenoteOn this page'], ['a', '#/people'])
        self.assertEqual(rows['Problems for the adminnoteOpens its own page'], ['a', '/admin-alerts'])
        self.assertEqual(rows['Screen helpNot built.Waiting for the owner'], ['div', None])
        self.assertEqual((rows['ElsewherenoteOpens its own page'][0], rows['ScriptnoteOn the Desk'][0]), ('div', 'div'),
                         'an address of another place is not a link')
        self.assertIn('Who <b>may</b>', seen[1]['detail'], 'text, never HTML')
        self.assertEqual(seen[2]['calls'], 2, 'choosing a group asks nothing again')
        waits = {row[2].split('\u00a0')[0]: row[1] for row in seen[0]['rows']}
        self.assertEqual(waits['New phones waiting3'], '#/home/people/phones')
        self.assertEqual(waits['Problems for the admin1,200'], '/admin-alerts')

    def test_the_groups_are_on_the_right_until_one_is_open(self):
        seen = self.run_page([('go', '#/home/people'), ('go', '#/')])
        for start in (seen[0], seen[2]):
            self.assertIn('All admin jobsPeople and rolesWho <b>may</b>2 jobsAlerts and supportProblems4 jobs', start['detail'])
            self.assertNotIn(['Back', '#/'], start['links'])
        self.assertIn(['Back', '#/'], seen[1]['links'])
        self.assertNotIn('4 jobs', seen[1]['detail'])
        lost = self.run_page(jobs=['offline'])[0]
        self.assertIn('No connection.', lost['detail'], 'the right side says why there are no groups')

    def test_an_old_copy_of_the_page_is_read_again(self):
        self.assertIn("addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });", CORE)

    def test_a_tick_is_never_the_picture_of_something_waiting(self):
        jobs = {'groups': [{'id': 'approvals', 'title': 'Approvals', 'subtitle': '', 'jobs': [job('exceptions', 'Attendance', 'key_phone')]}]}
        needs = dict(NEEDS, failed=[], queues=[queue('exceptions', 'Attendance problems', 2, AT)])
        pictures = dict(self.run_page(needs=[needs], jobs=[jobs])[0]['pictures'])
        self.assertEqual(next(p for words, p in pictures.items() if words.startswith('Attendance problems')), '#ac-i-problem')

    def test_search_over_groups_and_jobs(self):
        seen = self.run_page([('type', 'SCREEN'), ('type', 'alerts problems'), ('type', 'zzz'), ('type', '')])
        self.assertEqual(seen[1]['listed'], ['Screen helpAlerts and supportWaiting for the owner'])
        self.assertEqual(seen[2]['listed'][0], 'Alerts and supportProblems')
        self.assertIn('Nothing found. Try another word.', seen[3]['list'])
        self.assertIn('Needs you', seen[4]['list'])

    def test_an_unknown_address_shows_the_start_with_one_sentence(self):
        for address in ('#/nowhere', '#/%E0%A4%A'):
            seen = self.run_page([('go', '#/')], hash=address)
            self.assertEqual(seen[0]['note'], 'This page does not exist. Here is the start.')
            self.assertIn('Needs you', seen[0]['list'])
            self.assertEqual(seen[1]['note'], '')

    def test_refused_offline_and_busy_each_say_so(self):
        refused = {'status': 403, 'code': 'not_allowed', 'says': NOT_ADMIN}
        seen = self.run_page(needs=[refused], jobs=[refused])[0]
        self.assertEqual((seen['list'].count(NOT_ADMIN), seen['buttons'], seen['rows']), (2, [], []))
        self.assertIn('No connection. Try again when you have signal.', self.run_page(needs=['offline'])[0]['list'])
        seen = self.run_page([('wait', 11)], needs=[{'status': 503, 'html': True}, NEEDS])
        self.assertIn('The company system is busy. This page tries again by itself every 10 seconds. You need not do anything.', seen[0]['list'])
        self.assertIn('New phones waiting3 waiting', seen[1]['list'])

    def test_busy_really_asks_again_every_ten_seconds(self):
        busy = {'status': 503, 'html': True}
        seen = self.run_page([('wait', 9), ('wait', 1), ('wait', 9), ('wait', 1)], needs=[busy, busy, NEEDS])
        self.assertEqual([s['calls'] for s in seen], [2, 2, 3, 3, 4])
        self.assertEqual(['every 10 seconds' in s['list'] for s in seen], [True, True, True, True, False])

    def test_an_old_address_of_a_job_says_so_beside_the_list(self):
        seen = self.run_page([('go', '#/home/gone')])
        self.assertIn('This job was not found. The address may be old. Pick a job from the list.', seen[1]['detail'])
        self.assertIn('People and roles', seen[1]['list'])

    def test_hidden_after_five_minutes_without_use(self):
        seen = self.run_page([('wait', 299), ('move',), ('wait', 299), ('wait', 1), ('wait', 60), ('press', 'Show again')])
        self.assertIn('Needs you', seen[3]['all'], 'a movement counts as use')
        self.assertEqual((seen[4]['all'], seen[5]['all'], seen[5]['calls']), (HIDDEN + 'Show again',) * 2 + (2,))
        self.assertIn('Needs you', seen[6]['all'])
        self.assertEqual(seen[6]['calls'], 4, 'read again from the server')

    def test_the_bar_leads_to_the_views(self):
        self.run_page()
        self.assertEqual(self.out['nav'], [['#/', 'Home']])


if __name__ == '__main__':
    unittest.main()
