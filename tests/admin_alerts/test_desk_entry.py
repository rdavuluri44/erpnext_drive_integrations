"""P72, P53: the alert page, and no Alerts entry in the Desk's bar (owner, 29 November 2026: alerts move into the
Inbox, P121). Tiny fake Frappe; the real portal page and alert module are imported."""
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
STATE = {}


class Dict(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Redirect(Exception):
    pass


frappe = types.ModuleType('frappe')
frappe.Redirect, frappe.PermissionError, frappe.ValidationError = Redirect, type('PE', (Exception,), {}), Exception
frappe.whitelist = lambda **kw: (lambda f: f)
frappe.session = types.SimpleNamespace(user='admin@example.com')
frappe.local = types.SimpleNamespace(response={})
frappe.form_dict = {}   # the Desk page reads ?thinclient and ?own_window (P369)
frappe.get_roles = lambda user=None: STATE['roles'].get(user or frappe.session.user, [])
frappe.get_all = lambda doctype, **kw: STATE['get_all'](doctype, **kw)
frappe.defaults = types.SimpleNamespace(get_user_default=lambda key: 'Example Company')
frappe.db = types.SimpleNamespace(get_single_value=lambda *a: None)
frappe.log_error = lambda *a, **k: STATE['logged'].append(a)
frappe.throw = lambda message, exc=Exception: (_ for _ in ()).throw(exc(message))
frappe.db.get_value = lambda doctype, name, field: None
frappe.db.set_value = lambda doctype, name, field, value, update_modified=True: STATE['seen'].append((name, value, update_modified))
boot = types.ModuleType('frappe.boot')
boot.get_app_data = lambda: [{'app_name': 'erpnext', 'app_title': 'ERPNext', 'on_apps_screen': 1, 'sequence_id': 1}]
utils = types.ModuleType('frappe.utils')
utils.get_fullname = lambda: 'Admin Person'
utils.add_days = utils.escape_html = utils.get_url = utils.now_datetime = lambda *a, **k: None
oauth = types.ModuleType('frappe.utils.oauth')
oauth.get_oauth2_authorize_url = lambda provider, target: f'/oauth/{provider}?to={target}'
limiter = types.ModuleType('frappe.rate_limiter')
limiter.rate_limit = lambda **kw: (lambda f: f)
frappe.utils, utils.oauth = utils, oauth
# The Desk page gives a thin client's session call this session's CSRF token (P236).
sessions = types.ModuleType('frappe.sessions')
sessions.get_csrf_token = lambda: 'csrf-test'
# The Desk page also lists Cameras (P87), whose module imports werkzeug (Frappe's web library, not in CI).
werkzeug = types.ModuleType('werkzeug')
wrappers = types.ModuleType('werkzeug.wrappers')
wrappers.Response = type('Response', (), {})
werkzeug.wrappers = wrappers
sys.modules.update({'frappe': frappe, 'frappe.boot': boot, 'frappe.utils': utils, 'frappe.utils.oauth': oauth,
                    'frappe.rate_limiter': limiter, 'frappe.sessions': sessions, 'werkzeug': werkzeug, 'werkzeug.wrappers': wrappers})

from erpnext_drive_integrations.www import admin_alerts as page, place_holder  # noqa: E402


def alerts(doctype, filters=None, fields=None, **kw):
    if doctype != 'System Alert':
        return []
    return [Dict(name='a1', _seen=json.dumps(['admin@example.com'])), Dict(name='a2', _seen=None), Dict(name='a3')]


def reset(user='admin@example.com', conf=None, get_all=alerts):
    frappe.session.user = user
    frappe.conf = conf or {}
    STATE.update(roles={'admin@example.com': ['System Manager'], 'staff@example.com': ['Employee']},
                 get_all=get_all, logged=[], seen=[])


def entries():
    return {a['id']: a for a in place_holder.get_context(Dict()).portal_apps}


class DeskEntryTests(unittest.TestCase):
    def test_the_desk_lists_no_alerts_entry_even_for_an_admin(self):
        reset()
        apps = entries()
        self.assertNotIn('alerts', apps)
        self.assertIn('erpnext', apps)
        self.assertNotIn('admin_alerts', (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8'))
        self.assertTrue((ROOT / 'erpnext_drive_integrations/public/app-logos/alerts.svg').is_file(), 'kept for the Inbox')


class AlertPageTests(unittest.TestCase):
    def test_guest_goes_to_sign_in_and_others_are_refused(self):
        reset(user='Guest')
        with self.assertRaises(Redirect):
            page.get_context(Dict())
        self.assertEqual(frappe.local.response['location'], '/oauth/authentik?to=/admin-alerts')
        reset(user='staff@example.com')
        with self.assertRaises(frappe.PermissionError):
            page.get_context(Dict())

    def test_admin_sees_open_alerts_marked_and_then_seen(self):
        def rows(doctype, filters=None, fields=None, **kw):
            if filters.get('status') == 'Open':
                return [Dict(name='a1', status='Open', link='/desk', _seen=None),
                        Dict(name='a2', status='Open', link='javascript:x', _seen=json.dumps(['admin@example.com']))]
            return []
        reset(get_all=rows, conf={'cloud_alerts': {'links': [{'label': 'Grafana', 'url': 'https://grafana.example.com'},
                                                             {'label': 'Bad', 'url': 'javascript:alert(1)'}]}})
        context = page.get_context(Dict())
        self.assertEqual([(a['name'], a['unread'], a['link']) for a in context.open_alerts],
                         [('a1', True, '/desk'), ('a2', False, '')])
        self.assertEqual([l['label'] for l in context.admin_links], ['Grafana'])
        self.assertIn('tailnet', context.links_note)
        self.assertEqual(STATE['seen'], [('a1', json.dumps(['admin@example.com']), False)])
        self.assertEqual(page.no_cache, 1)


if __name__ == '__main__':
    unittest.main()
