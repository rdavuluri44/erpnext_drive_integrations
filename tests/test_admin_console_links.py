"""Every link, button target and route of the admin console (`/admin-console`): it must lead somewhere in this repository, and
the page it leads to must let the person in to whom the job list gives the link.

These checks fail if a view, a page, a route or a record type a link names is gone; if the job list offers a page whose own
check then refuses that person; if a script gains a link of its own that is not in the list below; or if a server text could
become an address of another place.
"""
import importlib
import json
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_console_home as home  # noqa: E402  (its fake site; imported as a module so its tests run once, there)

APP, jobs, DOCTYPES = home.APP, home.jobs, home.DOCTYPES
JS = {p.stem: p.read_text(encoding='utf-8') for p in (APP / 'public/admin_console').glob('*.js')}
VIEWS = set(re.findall(r"AC\.register\('(\w+)'", '\n'.join(JS.values())))
RULES = dict(re.findall(r"""["']from_route["']\s*:\s*["']([^"'<]+)["']\s*,\s*["']to_route["']\s*:\s*["']([^"']+)["']""",
                        '\n'.join(p.read_text(encoding='utf-8') for p in APP.glob('*/hooks.py'))))
SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'


def page_module(path):
    """The Python file Frappe runs for a page of ours: the page's name with underscores. None: there is no such page."""
    name = RULES.get(path, path).strip('/').replace('-', '_')
    html = [p for p in (APP / 'www').glob('*.html') if p.stem.replace('-', '_') == name]
    return f'erpnext_drive_integrations.www.{name}' if html and (APP / f'www/{name}.py').is_file() else None


class EveryTarget(unittest.TestCase):
    def test_the_views_are_the_five_and_every_route_names_one(self):
        from erpnext_drive_integrations.admin_board import setting_facts
        self.assertEqual(VIEWS, {'home', 'settings', 'people', 'history', 'support'})
        for name, script in JS.items():
            for route in re.findall(r"'#/(\w+)", script):
                self.assertIn(route, VIEWS, name)
        for *_group, listed in jobs.GROUPS:
            for job in listed:
                if job['where'] == jobs.CONSOLE:
                    page, _hash, route = job['url'].partition('#/')
                    self.assertTrue(page_module(page), job['id'])
                    view, _slash, topic = route.partition('/')
                    self.assertIn(view, VIEWS, job['id'])
                    if topic:  # one topic of the settings, by the server's own ID
                        self.assertIn((view, topic), {('settings', each) for each, _title in setting_facts.TOPICS})

    def test_the_addresses_written_in_the_scripts_are_these(self):
        """A new one must be added here, and so be looked at."""
        found = {m for script in JS.values() for m in re.findall(r"'(/[a-z][^' ]*)'", script)}
        self.assertEqual(found, {'/api/method/', SIGN_IN, '/admin-computer#'})
        self.assertTrue(page_module('/admin-computer'))
        sso = (APP / 'portal/sso.py').read_text(encoding='utf-8')
        self.assertRegex(sso, r'@frappe\.whitelist\(allow_guest=True, methods=\["GET"\]\)\ndef start_signin\(\)')

    def test_the_admin_board_leads_to_the_console(self):
        from erpnext_drive_integrations.admin_board import rules
        for visible in (True, False):
            links = [each['url'] for each in rules.shortcuts(visible)]
            self.assertEqual(links.count('/admin-console'), 1)
            for url in links:
                self.assertTrue(page_module(url), url)

    def test_a_change_link_opens_a_setting_that_may_be_changed_there(self):
        """The three parts the two scripts agree on: page, key, value, each encoded."""
        form = (APP / 'public/custom_hr/admin-computer.js').read_text(encoding='utf-8')
        self.assertIn("'/admin-computer#' + [page, key, value].map(encodeURIComponent).join('/')", JS['settings'])
        self.assertIn('const [name, key, value] = parts.map(decodeURIComponent);', form)
        self.assertIn('if (item && item.may_change) form(item, value);', form)

    @unittest.skipUnless(shutil.which('node'), 'needs Node')
    def test_an_address_of_another_place_is_no_link(self):
        """The two checks of the scripts themselves, tried with addresses only a wrong server answer could hold."""
        checks = [re.search(r'/\^.*?/(?=\.test\(\w+\.url)', JS[name]).group(0) for name in ('home', 'support')]
        away = ['javascript:alert(1)', ' javascript:alert(1)', 'data:text/html,x', 'https://example.com', '//example.com',
                '/\\example.com', '\\\\example.com', '/\t/example.com', '/\n\\example.com', '', 'admin-alerts']
        out = subprocess.run(['node', '-e', 'const [c, a] = JSON.parse(process.argv[1]);console.log(JSON.stringify(c.map((r) => '
                              'a.filter((u) => new Function("return " + r)().test(u)))))', json.dumps([checks, away])],
                             capture_output=True, text=True, check=True, timeout=30).stdout
        self.assertEqual(json.loads(out), [[], []])


class Context(dict):
    __getattr__, __setattr__ = dict.get, dict.__setitem__


class OnlyForThoseWhoMayOpenIt(home.Site):
    """The job list as each kind of person gets it; then each page of a link runs its own check of that same person."""
    NETWORK = home.Map.NETWORK
    WHO = {'the admin': (home.ADMIN, {'System Manager'}, {}),
           'the built-in account': ('Administrator', {'System Manager'}, {}),
           'another alert role': (home.ADMIN, {'Support'}, {'cloud_alerts': {'role': 'Support'}}),
           'another alert role that is HR': (home.ADMIN, {'Support', 'HR Manager'}, {'cloud_alerts': {'role': 'Support'}})}

    def opens(self, path):
        module = importlib.import_module(page_module(path))
        self.frappe.local.response_headers, self.frappe.local.flags = {}, types.SimpleNamespace()
        context = Context()
        with mock.patch.object(self.frappe, 'get_all', return_value=[]):  # who may open it, not what it lists
            module.get_context(context)
        return not context.refusal

    def test_no_link_ends_in_a_refusal(self):
        for who, (user, roles, conf) in self.WHO.items():
            self.frappe.session.user, self.user, self.roles = user, user, roles
            self.conf.clear()
            self.conf.update(conf, cloud_thinclient_approval={'url': 'https://approve.example.com'},
                             cloud_private_network=self.NETWORK)
            offered = [j for g in self.console.job_map()['groups'] for j in g['jobs'] if j['url']]
            self.assertTrue(offered, who)
            for job in offered:
                with self.subTest(who=who, job=job['id']):
                    if job['where'] == jobs.DESK:
                        name, = [d for d in DOCTYPES if jobs.desk_url(d) == job['url']]
                        self.assertTrue(self.has_permission(name))
                    else:
                        self.assertTrue(self.opens(job['url'].split('#')[0]))

    def test_what_is_not_offered_would_be_refused_or_is_not_set_up(self):
        """No page is kept from the admin without a reason."""
        self.conf['cloud_private_network'] = self.NETWORK
        without = {j['id'] for g in self.console.job_map()['groups'] for j in g['jobs'] if not j['url']}
        self.assertEqual(without, {j['id'] for *_g, listed in jobs.GROUPS for j in listed
                                   if j['where'] in (jobs.KEY_PHONE, jobs.NOT_READY)} | {'role_modules'})


if __name__ == '__main__':
    unittest.main()
