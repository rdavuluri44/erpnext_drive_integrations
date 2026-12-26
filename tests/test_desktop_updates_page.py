"""The administrators' page for updates of the Windows client (P198, /admin-updates): its Python with the real `admin_phone`,
its files, and its script run in Node with a small stand-in for the browser and the server.

These checks fail if a text differs from the table the owner agreed on 26 December 2026; if "Nothing was changed" is said
before the page knows it; if anybody but an administrator gets more than the refusal; if a name or a version is written as
HTML; if a window or a dialog of the browser is opened; or if the page calls anything but its six calls. Written with AI
assistance (Claude).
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_presence_gates as gates  # noqa: E402

fake = gates.fake
APP = ROOT / 'erpnext_drive_integrations'
SCRIPT = APP / 'public/desktop_updates/admin-updates.js'
JS = SCRIPT.read_text(encoding='utf-8')
HTML = (APP / 'www/admin-updates.html').read_text(encoding='utf-8')

# The table, word for word (owner, 26 December 2026).
OUT = 'All approved. Version 1.4 is out.'
READY = ('Version 1.5 is ready. Code: 7F3K-92QM-4T6P-XW2H. Compare it with the code on the build\'s page on GitHub. If they differ, '
         'do not approve.')
WAITING = 'Open the request on your phone and approve it with your fingerprint.'
APPROVED = 'Version 1.5 is approved. PCs get it at their next check.'
ENDING = 'Approve version 1.4 again before 23 February. After that, PCs stop getting updates.'
NOT_TRUSTED = 'Your phone cannot approve updates yet. Ask an administrator whose phone can.'
ADD = "Add Ravi's phone? Call them first and compare the code on their phone."
PAUSE = 'Pause ERP Desktop on all PCs? People have to stop working in it.'
FAILED = 'It did not work. Nothing was changed. Try again.'
APPROVE = 'Approve on my phone'
# Agreed for other pages, used here where the table has no word.
REASON = 'Reason (5 to 1,000 characters)'
WHY = 'Write why, in at least 5 characters.'
OFFLINE = 'No connection. Look on your phone to see if it was saved. This page looks again by itself.'
PAUSED = 'ERP Desktop is paused for a security update. Use your phone for now.'
NOT_ADMIN = 'Only the admin can do this.'
SIGN_IN = 'You signed in a long time ago. Sign in again to go on.'
NO_PHONES = 'No phone counts for updates yet. The owner adds the first one.'


class ThePage(unittest.TestCase):
    def context(self, user, roles=()):
        from erpnext_drive_integrations.www import admin_updates
        self.assertEqual(admin_updates.no_cache, 1)
        headers, self.flags = {}, types.SimpleNamespace(redirect_location=None)
        context = types.SimpleNamespace(refusal=None, csrf_token=None, http_status_code=None)
        with mock.patch.object(fake, 'session', types.SimpleNamespace(user=user)), \
                mock.patch.object(fake, 'local', types.SimpleNamespace(response_headers=headers, flags=self.flags)), \
                mock.patch.object(fake, 'get_roles', create=True, side_effect=lambda user=None: list(roles)), \
                mock.patch.object(fake, 'Redirect', type('Redirect', (Exception,), {}), create=True) as self.redirect, \
                mock.patch.object(fake, 'sessions', types.SimpleNamespace(get_csrf_token=lambda: 'csrf-1'), create=True):
            try:
                return admin_updates.get_context(context)
            finally:
                self.assertEqual(headers, {'Content-Security-Policy': "frame-ancestors 'self'"})

    def test_a_guest_goes_to_sign_in_and_comes_back(self):
        with self.assertRaises(Exception) as raised:
            self.context('Guest')
        self.assertIs(type(raised.exception), self.redirect)
        self.assertEqual(self.flags.redirect_location, '/login?redirect-to=%2Fadmin-updates')

    def test_anybody_but_an_administrator_gets_the_refusal_and_no_token(self):
        for user, roles in (('hr@example.com', ['HR Manager']), ('w@example.com', []), ('Administrator', ['System Manager'])):
            context = self.context(user, roles)
            self.assertEqual((context.refusal, context.http_status_code, context.csrf_token), (NOT_ADMIN, 403, None), user)

    def test_an_administrator_gets_the_page(self):
        context = self.context('admin@example.com', ['System Manager'])
        self.assertEqual((context.refusal, context.csrf_token, context.no_cache), (None, 'csrf-1', 1))


class TheFiles(unittest.TestCase):
    def test_the_refused_get_no_script(self):
        refused = re.sub(r'\{% if refusal %\}(.*?)\{% else %\}.*?\{% endif %\}', r'\1',
                         re.sub(r'\{% if not refusal %\}.*?\{% endif %\}', '', HTML, flags=re.S), flags=re.S)
        for word in ('{%', 'admin-updates.js', 'csrf', 'ac-main'):
            self.assertNotIn(word, refused)
        self.assertEqual(re.findall(r'\{\{(?!.*?\|e \}\}).*?\}\}', HTML), [], 'everything is escaped')

    def test_no_window_no_dialog_no_html_nothing_kept(self):
        for word in ('window.open', 'alert(', 'confirm(', 'prompt(', 'showModal', '_blank', 'innerHTML', 'outerHTML', 'insertAdjacentHTML',
                     'document.write', 'DOMParser', 'srcdoc', 'eval(', 'new Function', 'localStorage', 'sessionStorage', 'indexedDB',
                     'document.cookie', 'console.', 'postMessage'):
            self.assertNotIn(word, JS + HTML, word)
        self.assertEqual(re.findall(r'(?:https?:)?//[\w-]+\.\w+[^\s\'"]*', JS + HTML), [], 'nothing from another place')

    def test_only_its_calls_and_only_the_windows_product(self):
        self.assertEqual(set(re.findall(r"UPDATES \+ '(\w+)'|method: '(\w+)'|look\('(\w+)'", JS)),
                         {('overview', '', ''), ('', 'start_release', ''), ('', 'start_phones', ''), ('', '', 'change_cancel'), ('', '', 'change_status')})
        self.assertEqual(re.findall(r"PRODUCT = '(\w+)'", JS), ['windows'])
        self.assertNotIn('ERP Desktop', JS + HTML, 'the name comes from the setting')


# The browser as far as the script uses it. Setting HTML, opening a window and the browser's dialogs do not exist here, so using
# one of them fails.
HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [script, given] = process.argv.slice(1);
const {answers, steps} = JSON.parse(given);
class Text { constructor(text) { this.text = String(text); } get textContent() { return this.text; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.value = ''; }
  append(...all) { this.children.push(...all.map((c) => (typeof c === 'string' ? new Text(c) : c))); }
  replaceChildren(...all) { this.children = []; this.append(...all); }
  get textContent() { return this.children.map((c) => c.textContent).join(''); }
  set textContent(text) { this.children = [new Text(text)]; }
  focus() {}
  * all() { for (const c of this.children) if (c instanceof Node) { yield c; yield* c.all(); } }
}
let now = Date.parse('2027-02-10T06:00:00Z'), ticker = null;
class Clock extends Date { static now() { return now; } }
const calls = [], main = new Node('main'), note = new Node('div');
const all = (test) => [...main.all()].filter(test);
const context = {
  document: {createElement: (t) => new Node(t), querySelector: () => ({content: 'csrf-1'}), addEventListener() {},
    getElementById: (id) => ({'ac-main': main, 'ac-say': note})[id] || all((n) => n.id === id)[0]},
  window: {scrollTo() {}}, Date: Clock, AbortSignal: {timeout: () => null}, URLSearchParams, setInterval: (fn) => { ticker = fn; },
  fetch: async (url, options) => {
    const method = url.split('?')[0].split('.').pop();
    calls.push({method, http: options.method || 'GET', token: options.headers['X-Frappe-CSRF-Token'] || null,
      args: options.body ? JSON.parse(options.body) : Object.fromEntries(new URLSearchParams(url.split('?')[1]))});
    const queue = answers[method], answer = queue.length > 1 ? queue.shift() : queue[0];
    if (answer === 'down') throw new TypeError('no connection');
    if (answer === 'broken') return {status: 500, json: async () => ({exc_type: 'x'})};
    return {status: answer.code || answer.status ? answer.status || 417 : 200, json: async () => (answer.code || answer.status ? {code: answer.code,
      _server_messages: answer.says && JSON.stringify([JSON.stringify({message: answer.says})])} : {message: answer})};
  }};
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(setImmediate); };
(async () => {
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
  await settle();
  const seen = [];
  const look = () => seen.push({say: note.textContent, texts: all((x) => x.tag === 'p').map((x) => x.textContent), all: main.textContent,
    buttons: all((x) => ['button', 'a'].includes(x.tag)).map((x) => x.textContent), qr: all((x) => x.tag === 'img').map((x) => x.src),
    unsaved: context.window.cloudUnsaved()});
  look();
  for (const [what, a, b] of steps) {
    if (what === 'press') {
      const at = all((x) => x.tag === 'button' && x.textContent === a)[b || 0];
      if (!at) throw new Error('no button ' + a);
      if (at.onclick) at.onclick();
      else all((x) => x.tag === 'form' && [...x.all()].includes(at))[0].onsubmit({preventDefault() {}});
    }
    if (what === 'type') all((x) => x.tag === 'textarea')[b || 0].value = a;
    if (what === 'wait') for (let s = 0; s < a; s++) { now += 1000; ticker(); await settle(); }
    await settle();
    look();
  }
  process.stdout.write(JSON.stringify({seen, calls}), () => process.exit(0));
})().catch((e) => { process.stderr.write(String(e.stack)); process.exit(1); });
"""

V14 = {'version': '1.4', 'code': 'AAAA-BBBB-CCCC-DDDD', 'engine': 'x', 'creation': 'x', 'known': True}
V15 = dict(V14, version='1.5', code='7F3K-92QM-4T6P-XW2H')
RAVI = {'user': 'ravi@example.com', 'name': 'Ravi', 'code': '1111-2222-3333-4444'}
NOW = {'version': '1.4', 'code': V14['code'], 'issued': '2026-12-25T06:00:00Z', 'expires': '2027-02-23T06:00:00Z', 'paused': False, 'paused_below': None,
       'too_old_after': None, 'approved_on': 'x', 'phone_removed': False, 'over': False, 'ending': False}
STARTED = {'change': 'ID-1', 'qr': '<svg onload="x()"></svg>', 'state': 'waiting', 'because': None, 'expires_in_s': 300}


def view(out=None, releases=(V14,), others=(), phones=('P1',), **more):
    return {'product': 'windows', 'name': 'ERP Desktop', 'releases': list(releases), 'out': dict(NOW, **out) if out is not None else None,
            'phones': [{'code': code} for code in phones], 'others': list(others), 'config': {'product': 'x'}, 'pcs': [], **more}


def state(name, because=None):
    return dict(STARTED, state=name, because=because)


IS_OUT = view({})
IS_READY = view({}, [V14, V15])
NEW_OUT = view({'version': '1.5', 'issued': '2027-02-10T06:01:00Z'}, [V14, V15])
GO = [('type', 'a new version'), ('press', APPROVE)]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheScript(unittest.TestCase):
    def run_page(self, steps, *overview, **answers):
        answers = {'overview': list(overview), 'start_release': [STARTED], 'start_phones': [STARTED],
                   'computer_change_status': [state('waiting')], 'computer_change_cancel': [state('cancelled', 'cancelled')], **answers}
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps({'answers': answers, 'steps': steps})],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:1500])
        out = json.loads(done.stdout)
        self.calls = out['calls']
        return out['seen']

    def last(self, steps, *overview, **answers):
        return self.run_page(steps, *overview, **answers)[-1]

    def is_failed(self, seen):
        self.assertEqual((seen['all'], seen['buttons'], seen['say']), (FAILED + 'Try againClose', ['Try again', 'Close'], ''))

    def is_out(self, seen):
        self.assertEqual((seen['all'], seen['buttons'], seen['say']), (OUT + 'Pause', ['Pause'], ''))

    # ---------- the table ----------
    def test_nothing_new(self):
        self.is_out(self.last([], IS_OUT))
        self.assertEqual(self.calls, [{'method': 'overview', 'http': 'GET', 'token': None, 'args': {'product': 'windows'}}])

    def test_a_new_version_waiting_and_approved(self):
        seen = self.run_page(GO + [('wait', 4), ('press', 'Close')], IS_READY, NEW_OUT, computer_change_status=[state('done', 'saved')])
        self.assertEqual((seen[0]['all'], seen[0]['buttons']), (READY + REASON + APPROVE, [APPROVE]))
        self.assertEqual((seen[2]['texts'][0], seen[2]['buttons'], len(seen[2]['qr'])), (WAITING, ['Cancel'], 1))
        self.assertTrue(seen[2]['qr'][0].startswith('data:image/svg+xml,%3Csvg'))
        self.assertIn('Time left: 5:00', seen[2]['all'])
        self.assertEqual((seen[3]['all'], seen[3]['buttons']), (APPROVED + 'Close', ['Close']))
        self.assertEqual(seen[4]['all'], 'All approved. Version 1.5 is out.Pause')
        self.assertEqual(self.calls[1], {'method': 'start_release', 'http': 'POST', 'token': 'csrf-1',
                                         'args': {'product': 'windows', 'version': '1.5', 'reason': 'a new version'}})

    def test_the_highest_version_this_server_can_approve_is_offered(self):
        v110, strange = dict(V15, version='1.10'), dict(V15, version='2.0', known=False)
        for releases, first in (((V14, V15, v110, strange), 'Version 1.10 is ready.'), ((V14, dict(V14, version='1.3')), OUT), ((strange,), OUT),
                                ((dict(V14, version='1.4.0'),), OUT)):
            self.assertTrue(self.last([], view({}, releases))['all'].startswith(first), first)
        self.assertTrue(self.last([], view(None, [V15]))['all'].startswith(READY))

    def test_an_approval_about_to_end(self):
        seen = self.last(GO, view({'ending': True, 'too_old_after': '2027-03-01'}))
        self.assertEqual(self.calls[-1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 0, 'too_old_after': '2027-03-01', 'reason': 'a new version'})
        self.assertEqual(seen['texts'][0], WAITING)
        seen = self.last([], view({'ending': True}))
        self.assertEqual((seen['all'], seen['buttons']), (ENDING + REASON + APPROVE, [APPROVE]))
        both = self.last([('type', 'a new version', 1), ('press', APPROVE, 1)], view({'ending': True}, [V14, V15]))
        self.assertEqual((both['texts'][0], self.calls[-1]['args']['version']), (WAITING, '1.4'))

    def test_an_approval_the_pcs_refuse_now_is_asked_for_like_a_new_one(self):
        for why in ('over', 'phone_removed'):
            seen = self.last([], view({why: True}))
            self.assertEqual(seen['all'], READY.replace('1.5', '1.4').replace(V15['code'], V14['code']) + REASON + APPROVE)

    def test_this_phone_does_not_count(self):
        seen = self.run_page(GO + [('press', 'Close')], IS_READY, start_release=[{'code': 'phone_not_trusted', 'says': 'x'}])
        self.assertEqual((seen[2]['all'], seen[2]['buttons'], seen[2]['say']), (NOT_TRUSTED + 'Close', ['Close'], ''))
        self.assertTrue(seen[3]['all'].startswith(READY))

    def test_a_phone_is_added(self):
        before = view({}, others=[RAVI])
        seen = self.run_page([('press', "Add Ravi's phone?"), ('type', 'she asked me'), ('press', APPROVE), ('wait', 4)], before, view({}, phones=('P1', RAVI['code'])),
                             computer_change_status=[state('done')])
        self.assertEqual(seen[0]['buttons'], ['Pause', "Add Ravi's phone?"])
        self.assertEqual((seen[1]['texts'], seen[1]['buttons']), ([ADD, RAVI['code']], [APPROVE, 'Cancel']))
        self.assertEqual(self.calls[1]['args'], {'product': 'windows', 'add': 'ravi@example.com', 'reason': 'she asked me'})
        self.is_out(seen[4])
        self.is_out(self.last([('press', "Add Ravi's phone?"), ('press', 'Cancel')], before, IS_OUT))
        self.assertEqual({call['method'] for call in self.calls}, {'overview'}, 'Cancel asks for nothing')

    def test_a_pause(self):
        paused = view({'paused': True, 'issued': 'later'})
        seen = self.run_page([('press', 'Pause'), ('type', 'a flaw'), ('press', APPROVE), ('wait', 4)], IS_OUT, paused, computer_change_status=[state('done')])
        self.assertEqual((seen[1]['all'], seen[1]['buttons']), (PAUSE + REASON + APPROVE + 'Cancel', [APPROVE, 'Cancel']))
        self.assertEqual(self.calls[1]['args'], {'product': 'windows', 'version': '1.4', 'paused': 1, 'reason': 'a flaw'})
        self.assertEqual((seen[4]['all'], seen[4]['buttons']), (PAUSED, []))
        self.is_out(self.last([('press', 'Pause'), ('press', 'Cancel')], IS_OUT))
        self.last(GO, view({'paused': True, 'ending': True}))
        self.assertEqual(self.calls[-1]['args']['paused'], 1, 'approved again it stays paused')
        self.assertIn('Pause Other name on all PCs?', self.last([('press', 'Pause')], dict(IS_OUT, name='Other name'))['all'])

    # ---------- it did not work ----------
    def test_a_refusal_changed_nothing(self):
        for code in ('release_unknown', 'release_older', 'release_phones', 'pause_invalid', 'field_not_possible', 'limit_reached', 'signature_needed',
                     'qr_unavailable', 'in_progress', 'product_off', 'person_invalid', 'nothing_to_change', 'phones_missing'):
            self.is_failed(self.last(GO, IS_READY, start_release=[{'code': code, 'says': 'the server says why'}]))
        seen = self.last(GO + [('press', 'Try again')], IS_READY, start_release=[{'code': 'in_progress'}, STARTED])
        self.assertEqual(seen['texts'][0], WAITING)
        self.assertEqual(self.calls[-1]['args'], self.calls[-2]['args'])
        self.assertTrue(self.last(GO + [('press', 'Close')], IS_READY, start_release=[{'code': 'in_progress'}])['all'].startswith(READY))

    def test_a_lost_start_is_looked_up_before_anything_is_said(self):
        for lost in ('down', 'broken'):
            seen = self.run_page(GO + [('wait', 4), ('wait', 4)], IS_READY, 'down', 'down', IS_READY, start_release=[lost])
            for each in seen[2:4]:
                self.assertEqual((each['say'], each['all']), (OFFLINE, ''))
            self.is_failed(seen[4])

    def test_a_lost_state_is_asked_again(self):
        seen = self.run_page(GO + [('wait', 4), ('wait', 4)], IS_READY, computer_change_status=['down', state('done')])
        self.assertEqual((seen[3]['say'], seen[3]['texts'][0]), (OFFLINE, WAITING))
        self.assertEqual((seen[4]['say'], seen[4]['texts'][0]), ('', APPROVED))

    def test_a_request_that_ended_without_the_phone(self):
        for ended in (state('cancelled', 'not_me'), state('cancelled', 'replaced'), {'code': 'change_unknown'}):
            seen = self.run_page(GO + [('wait', 4)], IS_READY, computer_change_status=[ended])
            self.is_failed(seen[3])
            self.assertEqual([call['method'] for call in self.calls][-2:], ['computer_change_status', 'overview'], 'read again first')

    def test_the_time_is_over_but_the_phone_was_faster(self):
        """An approval of the last second is told as approved, and "nothing was changed" only when it is so."""
        over = [state('expired')]
        seen = self.run_page(GO + [('wait', 312), ('wait', 8)], IS_READY, computer_change_status=over)
        self.assertEqual(seen[3]['texts'][0], WAITING)
        self.is_failed(seen[4])
        self.assertEqual(self.last(GO + [('wait', 320)], IS_READY, NEW_OUT, computer_change_status=over)['texts'][0], APPROVED)
        other = view({'issued': 'by somebody else', 'paused': True}, [V14, V15])
        seen = self.last(GO + [('wait', 320)], IS_READY, other, computer_change_status=over)
        self.assertEqual(seen['texts'][0], PAUSED, 'something was changed: what holds now')
        self.assertNotIn(FAILED, seen['all'])

    def test_cancel(self):
        seen = self.run_page(GO + [('press', 'Cancel')], IS_READY)
        self.assertTrue(seen[3]['all'].startswith(READY))
        self.assertEqual([call['method'] for call in self.calls][-2:], ['computer_change_cancel', 'overview'])
        self.assertEqual(self.last(GO + [('press', 'Cancel')], IS_READY, NEW_OUT, computer_change_cancel=[state('done')])['texts'][0], APPROVED,
                         'the phone was faster')
        self.assertEqual(self.last(GO + [('press', 'Cancel')], IS_READY, computer_change_cancel=['down'])['say'], OFFLINE)

    # ---------- the rest ----------
    def test_who_may_not(self):
        for code, says in (('not_allowed', NOT_ADMIN), ('computer_only', 'x'), ('admin_paused', 'x')):
            seen = self.last([('wait', 60)], {'code': code, 'says': says, 'status': 403})
            self.assertEqual((seen['say'], seen['all'], len(self.calls)), (says, '', 1))
        for refusal in ({'code': 'sign_in_again', 'says': SIGN_IN}, {'status': 401, 'says': SIGN_IN}):
            seen = self.last([], refusal)
            self.assertEqual((seen['say'], seen['buttons']), (SIGN_IN, ['Sign in']))
        self.assertEqual(self.last(GO, IS_READY, start_release=[{'code': 'not_allowed', 'says': NOT_ADMIN}])['say'], NOT_ADMIN)
        self.assertEqual(self.last(GO + [('wait', 4)], IS_READY, computer_change_status=[{'code': 'sign_in_again', 'says': SIGN_IN}])['say'], SIGN_IN)

    def test_no_connection_at_the_start(self):
        seen = self.run_page([('wait', 4)], 'down', IS_OUT)
        self.assertEqual((seen[0]['say'], seen[0]['all']), (OFFLINE, ''))
        self.is_out(seen[1])

    def test_no_phone_counts_yet(self):
        self.assertEqual(self.last([], view(None, [], [RAVI], [], config=None))['all'], NO_PHONES)
        self.assertEqual(self.last([], view(None, []))['all'], '', 'nothing approved and nothing to approve: no agreed word')

    def test_a_reason_is_needed_and_counts_as_unsaved(self):
        seen = self.run_page([('press', APPROVE), ('type', ' abcd '), ('press', APPROVE)], IS_READY)
        self.assertEqual([each['say'] for each in seen], ['', WHY, WHY, WHY])
        self.assertEqual([each['unsaved'] for each in seen], [False, False, True, True])
        self.assertEqual(len(self.calls), 1)
        seen = self.last(GO, IS_READY, start_release=[{'code': 'text_not_allowed', 'says': 'This text has hidden characters.'}])
        self.assertEqual((seen['say'], seen['unsaved']), ('This text has hidden characters.', True), 'what was typed stays')
        self.assertFalse(self.last(GO, IS_READY)['unsaved'])

    def test_names_and_versions_are_only_text(self):
        bad = '<img src=x onerror=y()>'
        seen = self.last([('press', f"Add {bad}'s phone?")], view({}, others=[dict(RAVI, name=bad)]))
        self.assertIn(f"Add {bad}'s phone?", seen['texts'][0])
        self.assertEqual(seen['qr'], [])
        self.assertIn(bad, self.last([], view(None, [dict(V15, code=bad)]))['all'])


if __name__ == '__main__':
    unittest.main()
