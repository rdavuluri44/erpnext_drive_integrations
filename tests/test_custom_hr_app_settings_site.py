"""custom-hr: the phone app's settings on a (faked) site (P141, P142, P143; the review of 7c2511c).

The real modules run here (app_settings, face_settings, app_start, app_release, access, the doctype controllers,
team_tasks' trail rule) against a small fake Frappe: the stored settings, the numbered settings versions, the owner
named on the server, writes that went around the page, the stricter of then and now, the start answer, the download
page's limit, headers and file. Nothing here needs a live site.
"""
import hashlib
import importlib
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOW = datetime(2026, 12, 1, 9)
PKG = 'erpnext_drive_integrations.custom_hr'
FRESH = (f'{PKG}.access', f'{PKG}.ownership', f'{PKG}.app_release', f'{PKG}.app_start',
         f'{PKG}.doctype.phone_app_settings.phone_app_settings',
         f'{PKG}.doctype.phone_app_settings_version.phone_app_settings_version',
         f'{PKG}.doctype.field_face_settings.field_face_settings')
FAKED = ('frappe', 'frappe.utils', 'frappe.utils.response', 'frappe.model', 'frappe.model.document',
         'frappe.rate_limiter', 'werkzeug', 'werkzeug.wrappers', 'erpnext_drive_integrations.admin_alerts.api',
         'erpnext_drive_integrations.portal.sso')
OWNERS = ({'user': 'owner@x', 'sub': 'sub-owner'},)


class Refused(Exception):
    pass


class Duplicate(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


class Response:
    def __init__(self, body=b'', status=200, mimetype=None):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}


class Site:
    """The fake site: singles, settings versions, users and their roles, the admin alert inbox, the error log."""

    def __init__(self, folder):
        self.singles = {'Phone App Settings': {}, 'Field Face Settings': {}}
        self.rules = []
        self.versions = []
        self.roles = {'admin@x': {'System Manager'}, 'owner@x': {'System Manager'}, 'hr@x': {'HR User'},
                      'Administrator': {'System Manager'}}
        self.users = {'admin@x': Row(enabled=1, full_name='An Admin'), 'owner@x': Row(enabled=1, full_name='The Owner'),
                      'hr@x': Row(enabled=1, full_name='A Person'), 'gone@x': Row(enabled=0)}
        self.alerts, self.logged, self.sent, self.notices, self.mails, self.defaults = [], [], [], [], [], {}
        self.folder = folder
        self.columns = {'User': {'custom_chat_name'}}  # CH-T2: the field chat_rooms adds; gone on a site without chat
        # The sign-in subject of each person's current session (portal.sso.session_subject); none: a password session.
        self.subjects = {'owner@x': 'sub-owner', 'admin@x': 'sub-admin'}


def install(site, owners=OWNERS, limiter=True):
    """A fake Frappe for `site`, put in sys.modules; the modules under test are imported fresh on it."""
    frappe = types.ModuleType('frappe')
    frappe.conf = {'custom_hr_owners': list(owners)}
    frappe.flags = Row()
    frappe.local = types.SimpleNamespace()
    frappe.session = types.SimpleNamespace(user='admin@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DuplicateEntryError = Refused, Refused, Duplicate
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe._ = lambda text: text

    class Cache:
        store = {}

        def ping(self):
            return True

        def get_value(self, key, use_local_cache=True):
            return self.store.get(key)

        def set_value(self, key, value, expires_in_sec=None):
            self.store[key] = value

    frappe.cache = Cache()
    frappe.cache.store = {}

    def throw(message, exc=None):
        raise (exc or Refused)(message)

    frappe.throw = throw
    frappe.log_error = lambda title=None, message=None: site.logged.append(title)
    frappe.get_roles = lambda user=None: sorted(site.roles.get(user or frappe.session.user, set()))
    frappe.get_site_path = lambda *parts: str(site.folder.joinpath(*parts[1:]))

    def get_all(doctype, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        if doctype == 'Role':
            return sorted({r for roles in site.roles.values() for r in roles} | {'HR Manager', 'Employee'})
        if doctype == 'Phone App Module Rule':
            return [Row(role=r, modules=m) for r, m in site.rules]
        if doctype == 'Phone App Settings Version':
            rows = list(site.versions)
            if filters and 'changed_at' in filters:
                rows = [r for r in rows if r.changed_at <= filters['changed_at'][1]]
            rows.sort(key=lambda r: r.version, reverse='desc' in (order_by or ''))
            return [Row({k: r[k] for k in fields}) for r in rows][:limit or None]
        return []

    frappe.get_all = get_all

    def get_value(doctype, name, field=None, *a, **k):
        if doctype == 'User':
            return (site.users.get(name) or Row()).get(field)
        if doctype == 'Employee':
            return 'A Worker' if field == 'employee_name' else None
        return None

    def sql(query, values=None, as_dict=False):
        assert 'FOR UPDATE' in query
        rows = sorted(site.versions, key=lambda r: r.version, reverse=True)[:1]
        return [Row(version=r.version, settings=r.settings) for r in rows]

    frappe.db = types.SimpleNamespace(get_singles_dict=lambda doctype, cast=False: dict(site.singles.get(doctype, {})),
                                      get_value=get_value, sql=sql,
                                      has_column=lambda doctype, column: column in site.columns.get(doctype, ()), get_default=lambda key: site.defaults.get(key),
                                      set_default=lambda key, value: site.defaults.__setitem__(key, value))

    class Doc(Row):
        def __init__(self, values):
            super().__init__(values)
            self['flags'] = Row()

        def insert(self, ignore_permissions=False):
            if self.doctype == 'Notification Log':
                site.notices.append((self.for_user, self.subject))
                return self
            from erpnext_drive_integrations.custom_hr.doctype.phone_app_settings_version.phone_app_settings_version \
                import PhoneAppSettingsVersion
            PhoneAppSettingsVersion.before_insert(self)  # the real controller's check
            if any(r.version == self.version for r in site.versions):
                raise Duplicate(self.version)
            site.versions.append(Row(version=self.version, settings=self.settings, changed_at=self.changed_at,
                                     changed_by=self.changed_by, source=self.source))
            return self

    frappe.get_doc = lambda values: Doc(values)

    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: site.now
    utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    utils.get_url = lambda path='': 'https://erp.example.com' + path
    response = types.ModuleType('frappe.utils.response')

    def send_private_file(path):
        site.sent.append(path)
        sent = Response(b'')
        sent.headers['X-Accel-Redirect'] = '/protected/' + path
        return sent

    response.send_private_file = send_private_file
    model = types.ModuleType('frappe.model')
    document = types.ModuleType('frappe.model.document')

    class Document(Row):
        def __init__(self, values=None):
            super().__init__(values or {})
            self['flags'] = Row()

        def get(self, key, default=None):
            return dict.get(self, key, default)

        def set(self, key, value):
            self[key] = value

        def is_new(self):
            return not self.get('name')

    document.Document = Document
    limiter_module = types.ModuleType('frappe.rate_limiter')
    limits = []

    def rate_limit(**kw):
        limits.append(kw)
        return lambda fn: fn

    limiter_module.rate_limit = rate_limit
    werkzeug = types.ModuleType('werkzeug')
    wrappers = types.ModuleType('werkzeug.wrappers')
    wrappers.Response = Response
    alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
    alerts.enabled = lambda: True
    alerts.validate = lambda body: body
    alerts.upsert = lambda source, body: site.alerts.append((body['key'], body['state'], body['severity']))
    frappe.sendmail = lambda recipients=None, subject=None, message=None, delayed=True: site.mails.append(
        (tuple(recipients), subject))
    sso = types.ModuleType('erpnext_drive_integrations.portal.sso')
    sso.enabled = lambda: False  # P398: no copy of the owner record in a sign-in registry here
    sso.session_subject = lambda: site.subjects.get(frappe.session.user)
    modules = {'frappe': frappe, 'frappe.utils': utils, 'frappe.utils.response': response, 'frappe.model': model,
               'frappe.model.document': document, 'werkzeug': werkzeug, 'werkzeug.wrappers': wrappers,
               'erpnext_drive_integrations.admin_alerts.api': alerts, 'erpnext_drive_integrations.portal.sso': sso}
    if limiter:
        modules['frappe.rate_limiter'] = limiter_module
    else:
        sys.modules.pop('frappe.rate_limiter', None)
    frappe.utils = utils
    sys.modules.update(modules)
    import erpnext_drive_integrations.admin_alerts as package
    package.api = alerts
    import erpnext_drive_integrations.portal as portal
    portal.sso = sso
    for name in FRESH:
        forget(name)
    if not limiter:  # whatever imported it meanwhile: this site has no rate limiter
        sys.modules.pop('frappe.rate_limiter', None)
    site.now = NOW
    site.frappe, site.limits = frappe, limits
    return frappe


def forget(name):
    """Drop a module so it is imported again on this test's fake Frappe: from sys.modules and from its package (a
    `from package import module` would otherwise hand back the copy bound to an earlier test's fake)."""
    sys.modules.pop(name, None)
    parent, _, short = name.rpartition('.')
    package = sys.modules.get(parent)
    if package is not None and hasattr(package, short):
        delattr(package, short)


class SiteTest(unittest.TestCase):
    def setUp(self):
        saved = {name: sys.modules.get(name) for name in FAKED + FRESH}
        import erpnext_drive_integrations.admin_alerts as package
        import erpnext_drive_integrations.portal as portal
        had_api = getattr(package, 'api', None)
        had_sso = getattr(portal, 'sso', None)

        def restore():
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
            for holder, name, had in ((package, 'api', had_api), (portal, 'sso', had_sso)):
                if had is None:
                    if hasattr(holder, name):
                        delattr(holder, name)
                else:
                    setattr(holder, name, had)
        self.addCleanup(restore)
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        self.site = Site(folder)
        self.frappe = install(self.site, **self.options())
        self.a = importlib.import_module(f'{PKG}.app_settings')
        self.face = importlib.import_module(f'{PKG}.face_settings')

    def options(self):
        return {}

    def fresh(self, name):
        return importlib.import_module(f'{PKG}.{name}')

    def save_page(self, doctype, values, user):
        """The settings page's own save: validate on the real controller, store, then on_update."""
        self.frappe.session.user = user
        if doctype == 'Phone App Settings':
            module = self.fresh('doctype.phone_app_settings.phone_app_settings')
            doc = module.PhoneAppSettings({**self.site.singles[doctype], **values, 'module_rules': [],
                                           'doctype': doctype})
        else:
            module = self.fresh('doctype.field_face_settings.field_face_settings')
            doc = module.FieldFaceSettings({**self.site.singles[doctype], **values, 'doctype': doctype})
        doc.validate()
        self.site.singles[doctype] = {k: v for k, v in doc.items()
                                      if k not in ('flags', 'module_rules', 'name', 'doctype')}
        self.a.forget_newest()
        doc.on_update()
        return doc


class Owner(SiteTest):
    def test_only_a_user_listed_on_the_server_is_the_owner(self):
        access = self.fresh('access')
        self.frappe.session.user = 'owner@x'
        self.assertTrue(access.is_owner('owner@x'))
        self.frappe.session.user = 'admin@x'
        self.assertFalse(access.is_owner('admin@x'))  # a System Manager is the admin, not the owner
        self.assertFalse(access.is_owner('owner@x'))  # only the owner's own session proves it
        self.frappe.conf['custom_hr_owners'] = [{'user': 'gone@x', 'sub': 'sub-gone'}]
        self.site.subjects['gone@x'] = 'sub-gone'
        self.frappe.session.user = 'gone@x'
        self.assertFalse(access.is_owner('gone@x'))  # a disabled user is nobody's owner
        self.frappe.session.user = 'owner@x'
        for owners in ('owner@x', ['owner@x'], [{'user': 'owner@x'}], [{'user': 'owner@x', 'sub': ' '}]):
            self.frappe.conf['custom_hr_owners'] = owners  # no sign-in subject bound: nobody
            self.assertFalse(access.is_owner('owner@x'), owners)

    def test_the_owner_is_bound_to_the_sign_in_identity(self):
        # An admin who renames the owner's ERP account and makes a new one under the owner's name, or sets its
        # password, signs in as another subject (or with a password, as none): not the owner.
        access = self.fresh('access')
        self.frappe.session.user = 'owner@x'
        self.site.subjects['owner@x'] = 'sub-admin'
        self.assertFalse(access.is_owner('owner@x'))
        del self.site.subjects['owner@x']  # a password session
        self.assertFalse(access.is_owner('owner@x'))
        self.site.subjects['owner@x'] = 'sub-owner'
        self.assertTrue(access.is_owner('owner@x'))

    def test_administrator_only_while_installing_or_migrating(self):
        access = self.fresh('access')
        self.assertFalse(access.is_owner('Administrator'))
        for flag in ('in_install', 'in_migrate', 'in_patch'):
            self.frappe.flags.clear()
            self.frappe.flags[flag] = True
            self.assertTrue(access.is_owner('Administrator'), flag)

    def test_an_admin_cannot_change_a_security_setting_and_the_owner_can(self):
        with self.assertRaises(Refused):
            self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'admin@x')
        self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'owner@x')
        self.assertEqual(self.site.singles['Phone App Settings']['lock_away_minutes'], 10)
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')  # the rest is the admin's
        self.assertEqual(self.a.values()['lock_away_minutes'], 10)

    def test_copies_of_the_screen_are_blocked_until_the_owner_says_no(self):
        """Fails if the Windows client hears anything but yes or no, if an administrator can switch it, on the page or around it, or
        if a change is not kept as a version and told to the owner."""
        name, answered = 'erpnext_drive_integrations.thinclient_sessions.desktop_client_api', []
        self.frappe.whitelist = lambda **kw: (lambda fn: answered.append((fn.__name__, kw)) or fn)
        forget(name)
        self.addCleanup(forget, name)
        api = importlib.import_module(name)
        self.assertEqual(answered, [('settings', {'methods': ['GET']})])  # no guest
        self.assertEqual(api.settings(), {'screen_copies_blocked': True})
        label, page = self.a.BY_KEY['screen_copies_blocked'].label, 'Phone App Settings'
        with self.assertRaises(Refused):
            self.save_page(page, {'screen_copies_blocked': 'no'}, 'admin@x')
        self.save_page(page, {'remind_hours': 4}, 'owner@x')
        self.assertEqual((api.settings(), self.site.notices), ({'screen_copies_blocked': True}, []))
        self.save_page(page, {'screen_copies_blocked': 'no'}, 'owner@x')
        self.assertEqual(api.settings(), {'screen_copies_blocked': False})
        self.assertEqual((len(self.site.notices), self.site.mails), (1, [(('owner@x',), label)]))
        newest = self.site.versions[-1]
        self.assertEqual((json.loads(newest.settings)['app']['screen_copies_blocked'], newest.changed_by), ('no', 'owner@x'))
        self.save_page(page, {'screen_copies_blocked': 'yes'}, 'owner@x')
        self.site.singles[page]['screen_copies_blocked'] = 'no'  # written around the page
        self.a.forget_newest()
        self.assertEqual(api.settings(), {'screen_copies_blocked': True})

    def test_before_is_what_the_database_holds_not_what_the_form_claims(self):
        self.save_page('Phone App Settings', {'lock_away_minutes': 10}, 'owner@x')
        module = self.fresh('doctype.phone_app_settings.phone_app_settings')
        self.frappe.session.user = 'admin@x'
        doc = module.PhoneAppSettings({**self.site.singles['Phone App Settings'], 'lock_away_minutes': 20,
                                       'module_rules': [], 'doctype': 'Phone App Settings'})
        doc.get_doc_before_save = lambda: Row(lock_away_minutes=20)  # a form claiming the old value was 20
        with self.assertRaises(Refused):
            doc.validate()

    def test_the_face_security_numbers_too(self):
        with self.assertRaises(Refused):
            self.save_page('Field Face Settings', {'match_line': 0.5}, 'admin@x')
        self.save_page('Field Face Settings', {'match_line': 0.5}, 'owner@x')
        self.assertEqual(self.face.values()['match_line'], 0.5)


class ThePersonCheck(SiteTest):
    def test_only_the_owner_sets_it_lower_and_that_is_told(self):
        told, page = [], 'Phone App Settings'
        portal = types.ModuleType('erpnext_drive_integrations.portal')
        portal.same_person = types.SimpleNamespace(lowered=told.append)
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': portal}):
            self.assertEqual(self.a.values()['signin_person_check'], 'on')
            with self.assertRaises(Refused):
                self.save_page(page, {'signin_person_check': 'watch'}, 'admin@x')
            self.save_page(page, {'remind_hours': 4}, 'admin@x')
            self.assertEqual(told, [])
            for how in ('watch', 'watch', 'off', 'on'):
                self.save_page(page, {'signin_person_check': how}, 'owner@x')
        self.assertEqual(told, ['watch', 'off', 'on'])


class TheMailboxApproval(SiteTest):
    def test_watch_until_the_owner_decides_and_a_change_counts_at_once(self):
        from erpnext_drive_integrations.custom_hr import content_guard
        page = 'Phone App Settings'
        self.assertEqual(self.a.values()['mailbox_approval'], 'watch')
        with mock.patch.object(content_guard, 'setting_changed') as told:
            with self.assertRaises(Refused):
                self.save_page(page, {'mailbox_approval': 'off'}, 'admin@x')
            self.save_page(page, {'remind_hours': 4}, 'admin@x')
            told.assert_not_called()
            self.save_page(page, {'mailbox_approval': 'on'}, 'owner@x')
            told.assert_called_once()

    def test_an_administrator_changes_when_the_person_hears_of_an_opened_mailbox(self):
        from erpnext_drive_integrations.custom_hr import mailbox_message
        page = 'Phone App Settings'
        with mock.patch.object(mailbox_message, 'setting_changed') as told:
            with self.assertRaises(Refused):
                self.save_page(page, {'mailbox_opened_message': 'never'}, 'owner@x')
            with self.assertRaises(Refused):
                self.save_page(page, {'mailbox_hold_days': 30}, 'admin@x')
            told.assert_not_called()
            self.save_page(page, {'mailbox_opened_message': 'over'}, 'admin@x')
            told.assert_called_once_with('admin@x')


class TheBrowserBlock(SiteTest):
    """P198: the owner switches it on only with a way in of their own, and the sign-in service hears of each change at once."""
    def test_its_switch(self):
        told, why = [], ['no_windows_client']
        portal = types.ModuleType('erpnext_drive_integrations.portal')
        portal.browser_block = types.SimpleNamespace(why_not_on=lambda user: why[0], changed=lambda: told.append(1),
                                                     refuse_admin=lambda code, user: (_ for _ in ()).throw(Refused(f'{code} {user}')))
        page = 'Phone App Settings'
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': portal}):
            with self.assertRaisesRegex(Refused, 'no_windows_client owner@x'):
                self.save_page(page, {'browser_signin_block': 'yes'}, 'owner@x')
            why[0] = None
            with self.assertRaises(Refused):
                self.save_page(page, {'browser_signin_block': 'yes'}, 'admin@x')
            self.assertEqual(told, [])
            self.save_page(page, {'browser_signin_block': 'yes'}, 'owner@x')
            self.assertEqual(len(told), 1)
            why[0] = 'no_windows_client'
            self.save_page(page, {'remind_hours': 4}, 'admin@x')      # it is on already: another setting is saved as ever
            self.assertEqual(len(told), 1)
            self.save_page(page, {'browser_apple_mac': 'no'}, 'owner@x')
            self.save_page(page, {'browser_signin_block': 'no'}, 'owner@x')
            self.assertEqual(len(told), 3)


class TheTopPersonsSwitch(SiteTest):
    """Owner, 27 December 2026: only the owner switches it, on only when their phone has the screen (team_tasks/areas.py)."""
    def test_its_switch(self):
        from erpnext_drive_integrations.team_tasks import areas
        page, told = 'Phone App Settings', []
        with mock.patch.object(areas, 'why_not_on', return_value='area_no_screen') as why, mock.patch.object(areas, 'switched', side_effect=told.append):
            with self.assertRaisesRegex(Refused, 'area_no_screen'):
                self.save_page(page, {'areas_by_top_person': 'yes'}, 'owner@x')
            why.return_value = None
            with self.assertRaises(Refused):
                self.save_page(page, {'areas_by_top_person': 'yes'}, 'admin@x')
            self.assertEqual(told, [])
            self.save_page(page, {'areas_by_top_person': 'yes'}, 'owner@x')
            with self.assertRaises(Refused):
                self.save_page(page, {'areas_by_top_person': 'no'}, 'admin@x')
            self.save_page(page, {'remind_hours': 4}, 'admin@x')
            self.assertEqual(told, ['yes'])
            self.save_page(page, {'areas_by_top_person': 'no'}, 'owner@x')
            self.assertEqual(told, ['yes', 'no'])


class Versions(SiteTest):
    def test_every_save_that_changes_a_value_is_a_numbered_version(self):
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')  # no change: no new version
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')
        self.assertEqual([v.version for v in self.site.versions], [1, 2])
        self.assertEqual(self.a.settings_version(), 2)
        last = json.loads(self.site.versions[-1].settings)
        self.assertEqual((last['app']['remind_hours'], last['face']['reregistration_days']), (4, 9))

    def test_nobody_but_the_server_writes_a_version(self):
        module = self.fresh('doctype.phone_app_settings_version.phone_app_settings_version')
        forged = module.PhoneAppSettingsVersion({'version': 9, 'settings': '{}'})
        with self.assertRaises(Refused):
            forged.before_insert()
        forged.flags.server_record = True
        forged.before_insert()  # what record_version sets

    def test_a_number_taken_meanwhile_is_retried(self):
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        real = self.frappe.db.sql
        calls = []

        def stale(query, values=None, as_dict=False):  # the first read misses a save that came in between
            calls.append(query)
            return [] if len(calls) == 1 else real(query, values, as_dict)
        self.frappe.db.sql = stale
        self.site.singles['Phone App Settings']['remind_hours'] = 5
        self.assertEqual(self.a.record_version('Phone App Settings'), 2)
        self.assertEqual([v.version for v in self.site.versions], [1, 2])

    def test_in_force_reads_the_one_version_of_that_moment(self):
        self.save_page('Phone App Settings', {'location_max_age_minutes': 10}, 'admin@x')
        self.site.now = NOW + timedelta(hours=2)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 3}, 'admin@x')
        self.assertEqual(self.a.in_force(NOW + timedelta(hours=1))['app']['location_max_age_minutes'], 10)
        self.assertEqual(self.a.in_force(NOW + timedelta(hours=3))['app']['location_max_age_minutes'], 3)
        self.assertEqual(self.a.in_force(NOW - timedelta(hours=1))['app']['location_max_age_minutes'], 3)  # before any

    def test_the_stricter_of_then_and_now(self):
        self.save_page('Phone App Settings', {'location_max_age_minutes': 3, 'auto_check_out_hours': 8}, 'admin@x')
        self.site.now = NOW + timedelta(hours=2)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 10, 'auto_check_out_hours': 12}, 'admin@x')
        # A capture of the first hour: 3 then, 10 now -> 3. A capture now: 10.
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=1)), timedelta(minutes=3))
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=3)), timedelta(minutes=10))
        self.assertEqual(self.a.auto_check_out_hours(NOW + timedelta(hours=1)), 8)
        self.site.now = NOW + timedelta(hours=4)
        self.save_page('Phone App Settings', {'location_max_age_minutes': 2}, 'admin@x')
        self.assertEqual(self.a.location_max_age(NOW + timedelta(hours=3)), timedelta(minutes=2))  # now is stricter


class SignatureException(SiteTest):
    """P217 (S10), the owner's exception (owner, 14 December 2026: "ok"): phone-key signatures may be switched off on
    a production site, by the owner only, logged as a settings version, with a standing notice in the alert inbox.
    These fail if an admin can switch it off or back on, if a `no` written around the page is obeyed, or if the notice
    is missing while it is off or stays open after it is on again."""

    def test_the_owner_switches_it_off_on_production_and_the_notice_stands(self):
        self.assertFalse(self.a.test_tier())  # a production site
        with self.assertRaises(Refused):
            self.save_page('Phone App Settings', {'decision_signature': 'no'}, 'admin@x')
        self.assertEqual(self.site.alerts, [])
        self.save_page('Phone App Settings', {'decision_signature': 'no'}, 'owner@x')
        self.assertEqual(self.a.values()['decision_signature'], 'no')
        self.assertEqual(self.site.alerts, [('decision-signature-off', 'open', 'warning')])  # at once, not in an hour
        newest = json.loads(max(self.site.versions, key=lambda r: r.version).settings)
        self.assertEqual(newest['app']['decision_signature'], 'no')  # logged as a numbered settings version
        self.assertTrue(self.a.check_settings()['signature_off'])  # and kept standing hourly
        self.assertEqual(self.site.alerts[1], ('decision-signature-off', 'open', 'warning'))
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')  # the admin's other settings still save
        with self.assertRaises(Refused):  # but not ending the owner's exception
            self.save_page('Phone App Settings', {'decision_signature': 'yes'}, 'admin@x')
        self.save_page('Phone App Settings', {'decision_signature': 'yes'}, 'owner@x')
        self.assertEqual(self.site.alerts[-1], ('decision-signature-off', 'resolved', 'warning'))
        self.assertFalse(self.a.check_settings()['signature_off'])

    def test_a_no_written_around_the_page_is_not_obeyed(self):
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        self.site.singles['Phone App Settings']['decision_signature'] = 'no'  # a script wrote it
        self.a.forget_newest()
        self.assertEqual(self.a.values()['decision_signature'], 'yes')
        report = self.a.check_settings()
        self.assertEqual((report['held'], report['signature_off']), (['decision_signature'], False))
        self.assertIn(('phone-app-settings-held', 'open', 'critical'), self.site.alerts)


class NewSite(SiteTest):
    """P403: at the install Frappe saves every settings page before our own step sets the time of the link stamp."""
    STAMP = 'hr_link_stamp_since'

    def step(self, moment):
        """hr_writes.install and what custom_hr/setup.py does after it, at every install and migrate."""
        writes = self.fresh('hr_writes')
        fields = types.ModuleType('frappe.custom.doctype.custom_field.custom_field')
        fields.create_custom_fields = lambda spec, update=False: None
        self.frappe.db.exists = lambda *a: True
        self.frappe.db.savepoint = lambda name: None
        self.frappe.db.set_single_value = lambda doctype, key, value: self.site.singles[doctype].__setitem__(key, value)
        self.frappe.utils.now = lambda: moment
        self.a.forget_newest()
        with mock.patch.dict(sys.modules, {fields.__name__: fields}), mock.patch.object(writes, 'frappe', self.frappe):
            writes.install()
        self.a.record_version('Install or migrate')
        return self.a.check_settings()['held']

    def test_the_time_is_official_once_never_moves_and_raises_no_alarm(self):
        self.save_page('Phone App Settings', {}, 'Administrator')   # init_singles
        self.assertEqual(json.loads(self.site.versions[-1].settings)['app'][self.STAMP], '')
        for moment in ('2026-12-27 09:00:00.1', '2026-12-28 09:00:00.1', '2026-12-29 09:00:00.1'):   # the install, two migrates
            self.assertEqual(self.step(moment), [])
        self.assertEqual(self.site.singles['Phone App Settings'][self.STAMP], '2026-12-27 09:00:00')
        self.assertEqual(json.loads(self.site.versions[-1].settings)['app'][self.STAMP], '2026-12-27 09:00:00')
        self.assertEqual(len(self.site.versions), 2)
        self.assertNotIn('open', [state for key, state, _ in self.site.alerts if key == 'phone-app-settings-held'])

    def test_a_time_written_around_the_page_stays_unused_and_reported(self):
        self.save_page('Phone App Settings', {}, 'Administrator')
        self.step('2026-12-27 09:00:00')
        self.site.singles['Phone App Settings'].update({self.STAMP: '2030-01-01 00:00:00', 'lock_misses': 10})   # a script
        self.assertEqual(sorted(self.step('2026-12-28 09:00:00')), sorted([self.STAMP, 'lock_misses']))
        self.assertEqual(self.a.values()[self.STAMP], '2026-12-27 09:00:00')

    def test_the_step_makes_nothing_else_official(self):
        self.save_page('Phone App Settings', {}, 'Administrator')
        self.site.singles['Phone App Settings']['lock_misses'] = 10   # a script, before the step
        self.assertEqual(self.step('2026-12-27 09:00:00'), ['lock_misses'])


class AroundThePage(SiteTest):
    def test_a_security_value_written_without_the_page_is_not_used_and_alerted_hourly(self):
        self.save_page('Phone App Settings', {'lock_misses': 5}, 'admin@x')
        self.site.singles['Phone App Settings']['lock_misses'] = 10  # a script wrote it
        self.a.forget_newest()
        self.assertEqual(self.a.values()['lock_misses'], 5)
        self.assertEqual(self.site.alerts, [])  # a read never alerts (it may be rolled back, and it is at every capture)
        self.assertEqual(self.a.check_settings()['held'], ['lock_misses'])
        self.assertIn(('phone-app-settings-held', 'open', 'critical'), self.site.alerts)
        # The owner is told too (not only the admin role), once per change of what is held.
        self.assertEqual(self.site.notices, [('owner@x', 'A security setting was changed outside its page')])
        self.assertEqual(self.site.mails, [(('owner@x',), 'A security setting was changed outside its page')])
        self.a.check_settings()
        self.assertEqual(len(self.site.notices), 1)

    def test_someone_elses_save_cannot_make_the_written_value_official(self):
        self.save_page('Phone App Settings', {'lock_misses': 5}, 'admin@x')
        self.site.singles['Phone App Settings']['lock_misses'] = 10  # a script wrote it
        with self.assertRaises(Refused) as caught:  # compared with the newest version, not with the database
            self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        self.assertIn('a security setting was changed outside this page; only the owner can confirm or restore it',
                      str(caught.exception))
        self.save_page('Phone App Settings', {'lock_misses': 5, 'remind_hours': 4}, 'admin@x')  # back to the version
        self.save_page('Phone App Settings', {'lock_misses': 10}, 'owner@x')  # the owner may make it official
        self.assertEqual(self.a.values()['lock_misses'], 10)
        self.a.check_settings()
        self.assertEqual([a[:2] for a in self.site.alerts[-3:]], [('phone-app-settings-held', 'resolved'),
                                                                 ('phone-app-settings-invalid', 'resolved'),
                                                                 ('server-scripts-on', 'resolved')])

    def test_server_scripts_switched_on_are_reported_hourly(self):
        self.frappe.conf['server_script_enabled'] = 1
        self.assertTrue(self.a.check_settings()['server_scripts'])
        self.assertIn(('server-scripts-on', 'open', 'warning'), self.site.alerts)

    def test_an_install_or_migrate_never_makes_a_held_value_official_P311(self):
        # P311 review (20 December 2026): the migrate's own settings version (setup.install, after the patches) used
        # to record the raw stored values; held ones stay held now, on both pages, and the alert stays open.
        self.save_page('Phone App Settings', {'decision_resend_hours': 6, 'decision_resend_hours_payments': 0},
                       'owner@x')
        self.site.singles['Phone App Settings'].update(decision_resend_hours=72, decision_resend_hours_payments=4)
        self.site.singles['Field Face Settings']['match_line'] = 0.39  # scripts wrote them
        self.a.forget_newest()
        self.a.record_version('Install or migrate')  # what setup.install does on every migrate
        for row in self.site.versions:
            recorded = json.loads(row.settings)
            self.assertEqual((recorded['app']['decision_resend_hours'], recorded['app']['decision_resend_hours_payments'],
                              recorded['face']['match_line']), (6, 0, 0.45))
        self.assertEqual(sorted(self.a.check_settings()['held']),
                         ['decision_resend_hours', 'decision_resend_hours_payments', 'match_line'])
        self.assertIn(('phone-app-settings-held', 'open', 'critical'), self.site.alerts)
        setup = (ROOT / 'erpnext_drive_integrations/custom_hr/setup.py').read_text(encoding='utf-8')
        self.assertIn("app_settings.record_version('Install or migrate')", setup)  # never trust_stored there
        for page, part in (('phone_app_settings', 'app'), ('field_face_settings', 'face')):  # each save trusts its own
            code = (ROOT / f'erpnext_drive_integrations/custom_hr/doctype/{page}/{page}.py').read_text(encoding='utf-8')
            self.assertIn(f"record_version(self.doctype, trust=('{part}',))", code)

    def test_a_face_page_save_never_makes_a_held_app_value_official_P311(self):
        self.save_page('Phone App Settings', {'decision_resend_hours_payments': 0}, 'owner@x')
        self.site.singles['Phone App Settings']['decision_resend_hours_payments'] = 4  # a script wrote it
        self.a.forget_newest()
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')  # not the owner
        newest = json.loads(max(self.site.versions, key=lambda r: r.version).settings)
        self.assertEqual((newest['face']['reregistration_days'], newest['app']['decision_resend_hours_payments']), (9, 0))
        self.assertEqual(self.a.check_settings()['held'], ['decision_resend_hours_payments'])
        self.assertIn(('phone-app-settings-held', 'open', 'critical'), self.site.alerts)

    def test_an_app_page_save_never_makes_a_held_face_value_official_P311(self):
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')
        self.site.singles['Field Face Settings']['match_line'] = 0.39  # a script wrote it
        self.a.forget_newest()
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        newest = json.loads(max(self.site.versions, key=lambda r: r.version).settings)
        self.assertEqual((newest['app']['remind_hours'], newest['face']['match_line']), (4, 0.45))
        self.assertEqual(self.a.check_settings()['held'], ['match_line'])

    def test_a_face_number_written_without_the_page_too(self):
        self.save_page('Field Face Settings', {'reregistration_days': 9}, 'admin@x')
        self.site.singles['Field Face Settings']['match_line'] = 0.39
        self.a.forget_newest()
        self.assertEqual(self.face.values()['match_line'], 0.45)
        self.assertEqual(self.a.check_settings()['held'], ['match_line'])
        with self.assertRaises(Refused) as caught:
            self.save_page('Field Face Settings', {'reregistration_days': 10}, 'admin@x')
        self.assertIn('changed outside this page', str(caught.exception))

    def test_an_out_of_range_value_falls_back_alone(self):
        self.site.singles['Phone App Settings'].update(remind_hours=99, chat_keep_days=9)
        found = self.a.values()
        self.assertEqual((found['remind_hours'], found['chat_keep_days']), (2, 9))
        self.assertEqual(self.a.check_settings()['bad'], ['remind_hours'])
        self.assertIn(('phone-app-settings-invalid', 'open', 'warning'), self.site.alerts)


class StartAnswer(SiteTest):
    def setUp(self):
        super().setUp()
        # The limits of files in a mail have their own tests (test_mail_sending).
        name = 'erpnext_drive_integrations.file_links.mail_sending'
        stand_in = mock.patch.dict(sys.modules, {name: types.SimpleNamespace(for_start=lambda: None)})
        stand_in.start()
        self.addCleanup(stand_in.stop)

    def test_the_start_answer_on_a_site(self):
        self.site.rules = [('HR User', 'hr\ntasks')]
        self.save_page('Phone App Settings', {'remind_hours': 4}, 'admin@x')
        start = self.fresh('app_start')
        out = start.extras('hr@x', 'EMP-1')
        self.assertEqual(out['settings']['modules'], ['tasks', 'hr'])
        self.assertEqual(out['settings']['remind_hours'], 4)
        self.assertEqual(out['settings']['match_line'], 0.45)
        self.assertEqual(out['settings_version'], 1)
        self.assertEqual((out['employee_name'], out['role_word'], out['roles']), ('A Worker', 'HR Exec', ['HR User']))
        self.assertEqual(out['app_download_url'], 'https://erp.example.com/app-download')
        self.assertEqual((out['has_mailbox'], out['mailboxes'], out['office_mailbox']), (False, [], None))
        self.assertNotIn('latest_app_version', out)  # no release offered
        self.assertIsNone(out['chat_name'], 'no chat name yet: null')

    def test_p392_the_field_is_there_but_empty_the_chat_name_is_sent_as_null(self):
        start = self.fresh('app_start')
        for empty in (None, ''):
            self.site.users['hr@x']['custom_chat_name'] = empty
            out = start.extras('hr@x')
            self.assertIn('chat_name', out)
            self.assertIsNone(out['chat_name'])

    def test_p392_the_site_has_no_such_field_the_chat_name_is_left_out(self):
        start = self.fresh('app_start')
        self.site.users['hr@x']['custom_chat_name'] = 'asha.d'
        self.site.columns['User'].clear()  # a site without chat: the field was never made
        self.assertNotIn('chat_name', start.extras('hr@x'), 'not known is never "taken away"')

    def test_ch_t2_the_chat_name_is_sent_when_the_person_has_one_and_the_site_the_field(self):
        start = self.fresh('app_start')
        self.site.users['hr@x']['custom_chat_name'] = 'asha.d'
        self.assertEqual(start.extras('hr@x')['chat_name'], 'asha.d')
        from erpnext_drive_integrations.chat_rooms import sync
        self.assertEqual(start.CHAT_NAME_FIELD, sync.CHAT_NAME_FIELD)

    def test_the_release_is_announced_only_while_the_page_offers_it(self):
        start = self.fresh('app_start')
        (self.site.folder / 'app-release').mkdir()
        (self.site.folder / 'app-release' / 'app-1.4.0.apk').write_bytes(b'apk')
        self.site.singles['Phone App Settings'].update(latest_app_version='1.4.0',
                                                       latest_app_sha256=hashlib.sha256(b'apk').hexdigest())
        self.assertEqual(start.extras('hr@x')['latest_app_version'], '1.4.0')
        # REL-7: the file's SHA-256 goes with it, so the self-update checks what it downloaded.
        self.assertEqual(start.extras('hr@x')['latest_app_sha256'], hashlib.sha256(b'apk').hexdigest())
        self.site.singles['Phone App Settings']['latest_app_sha256'] = 'e' * 64
        self.frappe.cache.store.clear()
        self.assertNotIn('latest_app_version', start.extras('hr@x'))
        self.assertNotIn('latest_app_sha256', start.extras('hr@x'))


class DownloadLimit(SiteTest):
    def test_both_addresses_are_limited_per_address_and_hour_by_the_setting(self):
        release = self.fresh('app_release')
        self.assertEqual(len(self.site.limits), 2)
        for limit in self.site.limits:
            self.assertEqual((limit['seconds'], limit['methods'], limit['ip_based'], limit['user_based']),
                             (3600, ['GET'], True, False))
            self.assertEqual(limit['limit'](), 300)
        self.site.singles['Phone App Settings']['app_download_per_hour'] = 50
        self.assertEqual(self.site.limits[0]['limit'](), 50)
        self.assertTrue(release)

    def test_the_page_headers(self):
        release = self.fresh('app_release')
        page = release.page()
        self.assertEqual((page.status, page.mimetype), (200, 'text/html'))
        self.assertEqual(page.headers['Cache-Control'], 'no-store')
        self.assertIn("default-src 'none'", page.headers['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'none'", page.headers['Content-Security-Policy'])
        self.assertEqual(page.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('No release is offered', page.body)

    def test_the_file_through_the_web_server_and_404_without_a_release(self):
        release = self.fresh('app_release')
        self.assertEqual(release.file().status, 404)
        self.assertEqual(self.site.sent, [])
        (self.site.folder / 'app-release').mkdir()
        (self.site.folder / 'app-release' / 'app-1.4.0.apk').write_bytes(b'apk')
        self.site.singles['Phone App Settings'].update(latest_app_version='1.4.0',
                                                       latest_app_sha256=hashlib.sha256(b'apk').hexdigest())
        sent = release.file()
        self.assertEqual(self.site.sent, ['app-release/app-1.4.0.apk'])
        self.assertEqual(sent.mimetype, 'application/vnd.android.package-archive')
        self.assertEqual(sent.headers['Content-Disposition'], 'attachment; filename="app-1.4.0.apk"')
        self.assertEqual(sent.headers['X-Accel-Redirect'], '/protected/app-release/app-1.4.0.apk')


class NoLimiter(SiteTest):
    def options(self):
        return {'limiter': False}

    def test_without_the_rate_limiter_the_download_refuses_and_says_why(self):
        release = self.fresh('app_release')
        for call in (release.page, release.file):
            with self.assertRaises(Refused):
                call()
        self.assertEqual(len(self.site.logged), 2)
        self.assertIn('rate limiter', self.site.logged[0])


class TaskTrail(SiteTest):
    def test_the_trail_is_answered_only_to_the_people_the_setting_names(self):
        sys.modules.pop('erpnext_drive_integrations.team_tasks.api', None)
        sys.modules.pop('erpnext_drive_integrations.team_tasks.service', None)
        stub = types.ModuleType('erpnext_drive_integrations.team_tasks.service')
        saved = sys.modules.get('erpnext_drive_integrations.team_tasks.service')
        sys.modules['erpnext_drive_integrations.team_tasks.service'] = stub
        self.addCleanup(lambda: sys.modules.__setitem__('erpnext_drive_integrations.team_tasks.service', saved)
                        if saved else sys.modules.pop('erpnext_drive_integrations.team_tasks.service', None))
        self.addCleanup(sys.modules.pop, 'erpnext_drive_integrations.team_tasks.api', None)
        api = importlib.import_module('erpnext_drive_integrations.team_tasks.api')
        self.assertTrue(api._trail_visible('admin@x'))
        self.assertFalse(api._trail_visible('hr@x'))  # `admin`, the default
        self.site.singles['Phone App Settings']['trace_visible_to'] = 'all'
        self.assertTrue(api._trail_visible('hr@x'))


if __name__ == '__main__':
    unittest.main()
