"""P196: the Admin board. What it shows (counts, sources, the newest open alerts, device totals, links) and who sees
it, on plain rows and on a fake site with the real module. Read only: it changes nothing."""
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.admin_board import rules  # noqa: E402


def row(source, severity, status='Open', last='2026-12-07 10:00:00', title='t'):
    return {'source': source, 'severity': severity, 'status': status, 'last_seen': last, 'title': title}


class Rules(unittest.TestCase):
    def test_counts_only_open_alerts(self):
        rows = [row('a', 'critical'), row('a', 'warning'), row('b', 'warning'), row('b', 'info', 'Resolved'),
                {'source': 'x', 'severity': 'odd', 'status': 'Open'}, 'junk', None]
        self.assertEqual(rules.counts(rows), {'critical': 1, 'warning': 2, 'info': 0, 'total': 3})
        self.assertEqual(rules.counts(None)['total'], 0)

    def test_a_source_with_nothing_open_is_all_passing(self):
        out = rules.sources([row('backup', 'critical', 'Resolved')])
        self.assertEqual(out, [{'source': 'backup', 'open': 0, 'worst': '', 'last_seen': '2026-12-07 10:00:00',
                                'state': 'ok'}])

    def test_sources_are_listed_worst_first_then_by_name(self):
        rows = [row('zeta', 'info'), row('alpha', 'info', 'Resolved'), row('mid', 'warning'),
                row('mid', 'critical'), row('beta', 'info', 'Resolved')]
        got = [(s['source'], s['worst'], s['open']) for s in rules.sources(rows)]
        self.assertEqual(got, [('mid', 'critical', 2), ('zeta', 'info', 1), ('alpha', '', 0), ('beta', '', 0)])

    def test_last_report_is_the_latest_across_open_and_resolved(self):
        rows = [row('s', 'info', last='2026-12-06 09:00:00'), row('s', 'info', 'Resolved', last='2026-12-07 08:00:00')]
        self.assertEqual(rules.sources(rows)[0]['last_seen'], '2026-12-07 08:00:00')

    def test_the_newest_open_come_worst_first_and_are_limited(self):
        rows = [row('a', 'info', last=f'2026-12-07 0{n}:00:00', title=f'i{n}') for n in range(1, 8)]
        rows += [row('b', 'critical', last='2026-12-01 00:00:00', title='old critical'),
                 row('c', 'warning', 'Resolved', title='closed')]
        top = rules.newest_open(rows)
        self.assertEqual(len(top), rules.TOP_OPEN)
        self.assertEqual(top[0]['title'], 'old critical')
        self.assertEqual(top[1]['title'], 'i7')
        self.assertNotIn('closed', [r['title'] for r in top])

    def test_device_totals(self):
        devices = [{'online': True, 'weak_fingerprint': False}, {'online': False, 'weak_fingerprint': True},
                   {'online': True, 'weak_fingerprint': True}, 'junk']
        self.assertEqual(rules.devices_summary(devices), {'total': 3, 'online': 2, 'weak': 2})
        self.assertEqual(rules.devices_summary(None), {'total': 0, 'online': 0, 'weak': 0})

    def test_the_devices_link_only_when_the_page_is_visible(self):
        self.assertEqual([s['url'] for s in rules.shortcuts(False)], ['/admin-console', '/admin-alerts'])
        self.assertEqual([s['url'] for s in rules.shortcuts(True)], ['/private-network', '/admin-console', '/admin-alerts'])


class Site:
    """The real api and desk modules on a fake site."""

    def __init__(self, roles=('System Manager',), user='alice', enabled=True, network=None, nodes=None):
        self.roles, self.user, self.enabled, self.network, self.nodes = roles, user, enabled, network, nodes
        self.rows = []

    def load(self):
        import importlib
        for name in [n for n in sys.modules if n.startswith('erpnext_drive_integrations.admin_board.')
                     or n in ('erpnext_drive_integrations.admin_board.api',)]:
            sys.modules.pop(name)
        site = self
        frappe = types.ModuleType('frappe')
        frappe.session = types.SimpleNamespace(user=site.user)
        frappe.conf = {}
        frappe.PermissionError = type('PermissionError', (Exception,), {})
        frappe.whitelist = lambda **k: (lambda f: f)

        def throw(message, exc=Exception):
            raise exc(message)
        frappe.throw = throw
        frappe.get_all = lambda doctype, filters=None, fields=None, order_by=None: [
            dict(r) for r in site.rows if r['status'] == filters.get('status')]
        utils = types.ModuleType('frappe.utils')
        utils.add_days = lambda value, days: value
        utils.now_datetime = lambda: 'now'
        alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        alerts.DOCTYPE = 'System Alert'
        import re
        alerts.LINK = re.compile(r'/[^\s]*')
        alerts.enabled = lambda: site.enabled
        alerts.is_admin = lambda user=None: 'System Manager' in site.roles
        alerts.links = lambda: [{'label': 'Grafana', 'url': 'https://g.example.com', 'note': ''}]
        alerts.LINKS_NOTE = 'note'
        pkg = types.ModuleType('erpnext_drive_integrations.admin_alerts')
        pkg.api = alerts
        network = types.ModuleType('erpnext_drive_integrations.private_network.api')
        from erpnext_drive_integrations.private_network import headscale, rules as net_rules
        network.config = lambda: net_rules.settings(site.network) if site.network else None
        network.allowed = lambda settings=None: bool(settings) and 'System Manager' in site.roles
        saved = {k: sys.modules.get(k) for k in ('frappe', 'frappe.utils', 'erpnext_drive_integrations.admin_alerts',
                                                  'erpnext_drive_integrations.admin_alerts.api',
                                                  'erpnext_drive_integrations.private_network.api')}
        sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'erpnext_drive_integrations.admin_alerts': pkg,
                            'erpnext_drive_integrations.admin_alerts.api': alerts,
                            'erpnext_drive_integrations.private_network.api': network})
        site._restore = saved
        site._headscale = headscale
        if site.nodes is not None:
            nodes = site.nodes

            class Fake:
                def __init__(self, settings):
                    pass

                def nodes(self):
                    if isinstance(nodes, Exception):
                        raise nodes
                    return nodes
            self._real = headscale.Headscale
            headscale.Headscale = Fake
        return importlib.import_module('erpnext_drive_integrations.admin_board.api'), frappe

    def close(self):
        for key, value in self._restore.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
        if hasattr(self, '_real'):
            self._headscale.Headscale = self._real
        for name in [n for n in sys.modules if n.startswith('erpnext_drive_integrations.admin_board.')]:
            if name.endswith(('.api', '.desk')):
                sys.modules.pop(name)


NETWORK = {'base_url': 'https://vpn.example.com', 'api_key': 'hs_' + 'k' * 40}


class Page(unittest.TestCase):
    def run_site(self, **kw):
        site = Site(**kw)
        self.addCleanup(site.close)
        return site, site.load()

    def test_an_administrator_sees_the_board(self):
        site, (api, _) = self.run_site()
        site.rows = [row('backup', 'critical'), row('drift', 'info', 'Resolved')]
        data = api.collect()
        self.assertEqual(data['counts']['critical'], 1)
        self.assertEqual([s['source'] for s in data['sources']], ['backup', 'drift'])
        self.assertEqual(data['tools'][0]['label'], 'Grafana')
        self.assertIsNone(data['devices'])
        self.assertEqual([s['url'] for s in data['shortcuts']], ['/admin-console', '/admin-alerts'])

    def test_others_are_refused_before_anything_is_read(self):
        for kw in ({'roles': ('HR Manager',)}, {'user': 'Guest'}, {'enabled': False}):
            site, (api, frappe) = self.run_site(**kw)
            site.rows = [row('backup', 'critical')]
            self.assertFalse(api.allowed())
            with self.assertRaises(frappe.PermissionError):
                api.collect()

    def test_device_totals_come_from_the_control_server(self):
        nodes = [{'id': '1', 'givenName': 'a', 'online': True}, {'id': '2', 'givenName': 'b-weak', 'online': False}]
        site, (api, _) = self.run_site(network=NETWORK, nodes=nodes)
        data = api.collect()
        self.assertEqual(data['devices'], {'total': 2, 'online': 1, 'weak': 1})
        self.assertEqual(data['shortcuts'][0]['url'], '/private-network')

    def test_an_unreachable_control_server_does_not_stop_the_board(self):
        from erpnext_drive_integrations.private_network import headscale
        site, (api, _) = self.run_site(network=NETWORK, nodes=headscale.HeadscaleError('down'))
        site.rows = [row('backup', 'warning')]
        data = api.collect()
        self.assertEqual(data['counts']['warning'], 1)
        self.assertIn('could not be reached', data['devices']['error'])

    def test_the_gear_shows_for_administrators_only(self):
        site, _ = self.run_site()
        import importlib
        desk = importlib.import_module('erpnext_drive_integrations.admin_board.desk')
        self.assertEqual(desk.entries()[0]['url'], '/admin-board')
        site2, _ = self.run_site(roles=('HR Manager',))
        desk = importlib.reload(importlib.import_module('erpnext_drive_integrations.admin_board.desk'))
        self.assertEqual(desk.entries(), [])

    def test_admin_with_its_tabs_in_the_agreed_order(self):
        # P369 step 1 (the agreed screens, table C): Admin and Alerts for the alert-inbox role, Devices for the
        # private-network role, Thin clients for one of its sections; the icon opens on the first
        from unittest import mock
        import importlib
        site, _ = self.run_site(network=NETWORK, nodes=[])
        desk = importlib.import_module('erpnext_drive_integrations.admin_board.desk')
        with mock.patch.object(desk, 'sections', lambda: ['sessions']):
            entry = desk.entries()[0]
        self.assertEqual((entry['id'], entry['name'], entry['url']), ('admin', 'Admin', '/admin-board'))
        self.assertEqual([(t['id'], t['name'], t['url']) for t in entry['tabs']], [
            ('admin', 'Admin', '/admin-board'), ('alerts', 'Alerts', '/admin-alerts'),
            ('devices', 'Devices', '/private-network'), ('thin-clients', 'Thin clients', '/thin-clients')])
        with mock.patch.object(desk, 'sections', lambda: []):
            self.assertEqual([t['id'] for t in desk.entries()[0]['tabs']], ['admin', 'alerts', 'devices'])

    def test_someone_with_only_some_tabs_sees_only_those(self):
        from unittest import mock
        import importlib
        site, _ = self.run_site(roles=('HR Manager',))
        desk = importlib.import_module('erpnext_drive_integrations.admin_board.desk')
        with mock.patch.object(desk, 'sections', lambda: ['sessions']):
            entry = desk.entries()[0]
        self.assertEqual(entry['url'], '/thin-clients', 'Admin opens on the first tab this person may open')
        self.assertEqual([t['id'] for t in entry['tabs']], ['thin-clients'])
        with mock.patch.object(desk, 'sections', lambda: []):
            self.assertEqual(desk.entries(), [], 'no tab: no icon')

    def test_the_badges(self):
        from unittest import mock
        import importlib
        site, (api, frappe) = self.run_site()
        api.alerts.unread_count = lambda user: 4
        waiting = importlib.import_module('erpnext_drive_integrations.private_network.waiting')
        with mock.patch.object(waiting, 'waiting_count', lambda: 2):
            self.assertEqual(api.badges(), {'alerts': 4, 'waiting': 2})
        site2, (api2, _) = self.run_site(roles=('HR Manager',))
        api2.alerts.unread_count = lambda user: 4
        with mock.patch.object(waiting, 'waiting_count', lambda: None):
            self.assertEqual(api2.badges(), {'alerts': None, 'waiting': None})


class Files(unittest.TestCase):
    def test_the_page_and_the_logo_exist_and_the_page_changes_nothing(self):
        html = (ROOT / 'erpnext_drive_integrations/www/admin-board.html').read_text(encoding='utf-8')
        self.assertNotIn('<form', html)
        self.assertNotIn('<script', html)
        self.assertTrue((ROOT / 'erpnext_drive_integrations/public/app-logos/admin.svg').exists())

    # Frappe looks for a page's Python file under the page's name with hyphens turned into underscores
    # (`admin-board.html` -> `admin_board.py`); a Python file with a hyphen is never loaded, and the page renders
    # without its context (the 500 of 7 December 2026). `link-help.py` is older and only sets a title.
    KNOWN_HYPHENATED = {'link-help.py'}

    def test_a_page_python_file_has_no_hyphen(self):
        www = ROOT / 'erpnext_drive_integrations/www'
        bad = sorted(p.name for p in www.glob('*.py') if '-' in p.name and p.name not in self.KNOWN_HYPHENATED)
        self.assertEqual(bad, [], 'name the Python file with underscores: Frappe does not load a hyphenated one')

    def test_each_page_with_a_context_has_its_python_file_where_frappe_looks(self):
        www = ROOT / 'erpnext_drive_integrations/www'
        for page in ('admin-board', 'private-network'):
            self.assertTrue((www / f'{page}.html').exists(), page)
            self.assertTrue((www / (page.replace('-', '_') + '.py')).exists(), page)
            self.assertFalse((www / f'{page}.py').exists(), page)


if __name__ == '__main__':
    unittest.main()
