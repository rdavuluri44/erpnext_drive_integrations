"""P252 (owner, 14 December 2026): a sign-in that waited longer than the gateway's cookie lives ends on the gateway's
return address with an empty 400. The proxy shows our page instead, on that address only, and the page starts the
sign-in again at the page the person asked for, on the same site only, at most twice a minute."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from prepare_ingress import SIGNIN_RESTART_PAGE, prepare as ingress  # noqa: E402

PUBLIC = ROOT / 'erpnext_drive_integrations/public'
SCRIPT = PUBLIC / 'signin-restart.js'


def asset(path):
    """The file in our app's public folder that an /assets/erpnext_drive_integrations/ address serves."""
    prefix = '/assets/erpnext_drive_integrations/'
    assert path.startswith(prefix), path
    return PUBLIC / path[len(prefix):]


class Routes(unittest.TestCase):
    def test_production_route_shows_the_page_on_the_callback_only(self):
        http = yaml.safe_load((ROOT / 'deployment/config/proxy/identity-apps.yaml').read_text(encoding='utf-8'))['http']
        routers = http['routers']
        callback = routers['erp-public-auth-callback']
        self.assertEqual(callback['rule'], 'Host(`erp.example.com`) && Path(`/outpost.goauthentik.io/callback`)')
        self.assertEqual(callback['service'], 'public-authentik')
        self.assertGreater(callback['priority'], routers['erp-public-auth']['priority'])
        self.assertEqual(callback['middlewares'], ['public-signin-restart'])
        errors = http['middlewares']['public-signin-restart']['errors']
        self.assertEqual(errors['status'], ['400'])
        self.assertEqual(errors['service'], 'public-erp')
        self.assertEqual(errors['query'], SIGNIN_RESTART_PAGE)
        # only the callback gets it: the gateway's other addresses (start, sign_out, auth) keep their own answers
        others = [name for name, r in routers.items() if 'public-signin-restart' in r.get('middlewares', [])]
        self.assertEqual(others, ['erp-public-auth-callback'])

    def test_test_ingress_matches_production(self):
        hosts = {name: ('test.example.net' if name == 'erp' else 'test-' + name + '.example.net')
                 for name in ['erp', 'sso', 'drive', 'office', 'mail', 'dms', 'respond']}
        for profile in ({'hosts': hosts, 'ingress_prefix': 'isolated'},
                        {'hosts': hosts, 'ingress_prefix': 'isolated', 'tier': 'test',
                         'erp_test_identity_origin': 'https://test-sso.example.net'}):
            http = ingress(ROOT, profile)['http']
            callback = http['routers']['isolated-outpost-callback']
            self.assertEqual(callback['rule'], 'Host(`test.example.net`) && Path(`/outpost.goauthentik.io/callback`)')
            self.assertEqual(callback['service'], http['routers']['isolated-outpost']['service'])
            self.assertGreater(callback['priority'], http['routers']['isolated-outpost']['priority'])
            self.assertEqual(callback['middlewares'], ['isolated-signin-restart'])
            errors = http['middlewares']['isolated-signin-restart']['errors']
            self.assertEqual(errors, {'status': ['400'], 'service': 'isolated-erp', 'query': SIGNIN_RESTART_PAGE})
            self.assertIn('isolated-erp', http['services'])
            # the page's script is served without the sign-in gate (the bootstrap route's /assets/)
            self.assertIn('PathPrefix(`/assets/`)', http['routers']['isolated-erp-bootstrap']['rule'])

    def test_the_page_and_its_script_exist_and_load_without_inline_code(self):
        page = asset(SIGNIN_RESTART_PAGE).read_text(encoding='utf-8')
        self.assertIn('<script src="/assets/erpnext_drive_integrations/signin-restart.js"></script>', page)
        self.assertTrue(SCRIPT.exists())
        self.assertNotIn('<script>', page)
        for element in ('signin-restart-button', 'signin-restart-wait', 'signin-restart-stop'):
            self.assertIn('id="' + element + '"', page)
        self.assertIn('Sign in again', page)
        script = SCRIPT.read_text(encoding='utf-8')
        self.assertNotIn('console.', script, 'nothing is logged: the address carries the sign-in code and state')


def state(claims):
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return 'eyJhbGciOiJIUzI1NiJ9.' + part + '.c2lnbmF0dXJl'


HARNESS = r"""
const api = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = {};
out.targets = cases.targets.map((href) => api.target(href));
out.guards = cases.guards.map((c) => api.guard(c.tries, c.now));
// run() against a fake page and storage, three page loads in a row within a minute, then one after the minute
const store = {};
const storage = {getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); },
                 removeItem: (k) => { delete store[k]; }};
function page() {
  const el = (id) => ({id, hidden: id !== 'signin-restart-wait', attrs: {}, setAttribute(k, v) { this.attrs[k] = v; },
                       addEventListener() {}});
  const els = {};
  return {getElementById: (id) => (els[id] = els[id] || el(id)), els};
}
out.runs = [0, 1000, 2000, 61500].map((now) => {
  const doc = page(); const replaced = [];
  const loc = {href: cases.href, replace: (u) => replaced.push(u)};
  api.run(doc, loc, storage, now);
  return {replaced, button: doc.els['signin-restart-button'].hidden, href: doc.els['signin-restart-button'].attrs.href};
});
const broken = {getItem: () => { throw new Error('blocked'); }, setItem: () => {}, removeItem: () => {}};
const doc = page(); const replaced = [];
api.run(doc, {href: cases.href, replace: (u) => replaced.push(u)}, broken, 0);
out.noStorage = {replaced, button: doc.els['signin-restart-button'].hidden};
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Page(unittest.TestCase):
    BASE = 'https://erp.example.com/outpost.goauthentik.io/callback?X-authentik-auth-callback=true&code=abc&state='

    def run_js(self, cases):
        done = subprocess.run(['node', '-e', HARNESS, str(SCRIPT), json.dumps(cases)], capture_output=True, text=True,
                              check=True, timeout=30)
        return json.loads(done.stdout)

    def test_restart_goes_to_the_asked_page_on_the_same_site_only(self):
        hrefs = [
            self.BASE + state({'redirect': 'https://erp.example.com/app/leave-application/new?x=1#top'}),
            self.BASE + state({'redirect': 'https://evil.example.org/app'}),
            self.BASE + state({'redirect': 'http://erp.example.com/app'}),
            self.BASE + state({'redirect': 'javascript:alert(1)'}),
            self.BASE + state({'redirect': '//evil.example.org/x'}),
            self.BASE + state({'redirect': 'https://erp.example.com/outpost.goauthentik.io/callback?state=x'}),
            self.BASE + state({'redirect': 'https://erp.example.com/?X-authentik-auth-callback=true'}),
            self.BASE + state({'redirect': ''}),
            self.BASE + state({'sid': 'x'}),
            self.BASE + 'not-a-token',
            'https://erp.example.com/outpost.goauthentik.io/callback',
        ]
        out = self.run_js({'targets': hrefs, 'guards': [], 'href': hrefs[0]})
        self.assertEqual(out['targets'], ['/app/leave-application/new?x=1#top'] + ['/app'] * 10)

    def test_loop_guard_two_a_minute_then_the_button(self):
        out = self.run_js({'targets': [], 'href': self.BASE + state({'redirect': 'https://erp.example.com/app/todo'}),
                           'guards': [{'tries': [], 'now': 100000},
                                      {'tries': [90000, 95000], 'now': 100000},
                                      {'tries': [30000, 95000], 'now': 100000},
                                      {'tries': 'junk', 'now': 100000}]})
        self.assertEqual([g['go'] for g in out['guards']], [True, False, True, True])
        runs = out['runs']
        self.assertEqual([r['replaced'] for r in runs], [['/app/todo'], ['/app/todo'], [], ['/app/todo']])
        self.assertEqual([r['button'] for r in runs], [True, True, False, True])
        self.assertEqual(runs[2]['href'], '/app/todo')
        # without storage there is no guard, so the page never restarts on its own: the person presses the button
        self.assertEqual(out['noStorage'], {'replaced': [], 'button': False})


if __name__ == '__main__':
    unittest.main()
