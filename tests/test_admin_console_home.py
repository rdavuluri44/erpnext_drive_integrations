"""The admin console's start page (`admin_board/console.py`, `jobs.py`) on a fake site, with the real modules that own
the seven queues. Fails if a queue that could not be read is answered as 0 or hides the others, if somebody without the
role gets an answer, if a record is counted past the caller's own permission, if a name or a sentence of a record leaves
the server, or if a link leads to a page or record type this repository does not have."""
import contextlib
import json
import re
import sys
import time
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
sys.path.insert(0, str(ROOT))

from erpnext_drive_integrations.admin_board import jobs  # noqa: E402

DOCTYPES = {d['name']: d for d in (json.loads(p.read_text(encoding='utf-8')) for p in APP.glob('*/doctype/*/*.json'))
            if d.get('doctype') == 'DocType'}
ADMIN = 'admin@example.com'
NOW = datetime(2026, 12, 24, 22, 0, 0, 123456)
SECRET = 'Somebody Private'  # in every record: it must never be in an answer
GROUPS = ['people', 'sites', 'approvals', 'phones', 'faces', 'settings', 'alerts', 'history']
QUEUES = {'access', 'alerts', 'zones', 'sticks', 'exceptions', 'settings', 'removed'}


class Row(dict):
    __getattr__ = dict.get


class Frappe(types.ModuleType):
    """Only what is set below; anything else a module takes at its import is a mock."""

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return mock.MagicMock(name=name)


class Site(unittest.TestCase):
    def setUp(self):
        self.user, self.roles, self.unreadable = ADMIN, {'System Manager'}, set()
        self.tables = {name: [] for name in DOCTYPES}
        self.singles, self.broken, self.logged, self.cache = {}, set(), [], {}
        self.conf = {'cloud_thinclient_approval': {'url': 'https://approve.example.com'}}
        frappe = self.frappe = Frappe('frappe')
        frappe.__path__ = []
        for name in ('ValidationError', 'PermissionError', 'AuthenticationError', 'DoesNotExistError', 'Redirect',
                     'TimestampMismatchError', 'DuplicateEntryError', 'RateLimitExceededError', 'QueryTimeoutError',
                     'QueryDeadlockError', 'UniqueValidationError'):
            setattr(frappe, name, type(name, (Exception,), {}))
        frappe.whitelist = lambda **k: (lambda fn: setattr(fn, 'allowed', k) or fn)
        frappe._ = lambda text: text
        frappe.conf = self.conf
        frappe.session = types.SimpleNamespace(user=self.user)
        frappe.local = types.SimpleNamespace(response={}, site='erp.example.com')
        frappe.get_roles = lambda user=None: sorted(self.roles)
        frappe.throw = self.throw
        frappe.clear_messages = lambda: self.logged.append('cleared')
        frappe.log_error = lambda **k: self.logged.append(k)
        frappe.has_permission = self.has_permission
        frappe.get_list = self.get_list
        frappe.get_all = lambda doctype, **k: self.get_list(doctype, limit_page_length=0, **k)
        frappe.get_doc = lambda doctype, name: next(r for r in self.tables[doctype] if r['name'] == name)
        frappe.cache = types.SimpleNamespace(hgetall=lambda key: self.cache)
        frappe.db = types.SimpleNamespace(
            get_singles_dict=self.get_singles_dict, count=lambda doctype: len(self.read(doctype)),
            get_value=lambda *a, **k: None, exists=lambda *a, **k: None, get_default=lambda *a: None)
        utils = Frappe('frappe.utils')
        utils.__path__ = []
        utils.now_datetime = lambda: NOW
        utils.get_datetime = lambda v: v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
        utils.get_system_timezone = lambda: 'Asia/Kolkata'
        frappe.utils = utils
        fakes = {'frappe': frappe, 'frappe.utils': utils}
        for name in ('frappe.rate_limiter', 'frappe.utils.password', 'frappe.model', 'frappe.model.document',
                     'frappe.integrations', 'frappe.integrations.utils', 'frappe.sessions', 'frappe.utils.oauth',
                     'frappe.utils.background_jobs'):
            fakes[name] = Frappe(name)
            fakes[name].__path__ = []
        fakes['frappe.rate_limiter'].rate_limit = lambda **k: (lambda fn: fn)
        fakes['frappe.model.document'].Document = type('Document', (), {})
        # The app's modules are imported anew on this site and forgotten after the test.
        patch = mock.patch.dict(sys.modules, fakes)
        patch.start()
        self.addCleanup(patch.stop)
        for name in [n for n in sys.modules if n.split('.')[0] == 'erpnext_drive_integrations']:
            del sys.modules[name]
        from erpnext_drive_integrations.admin_board import console
        self.console = console

    def throw(self, message, exc=None, **_):
        raise (exc or self.frappe.ValidationError)(message)

    # ---------- the database ----------
    def read(self, doctype):
        if doctype in self.broken:
            raise RuntimeError(f'{SECRET}: table lost')
        return self.tables[doctype]

    def has_permission(self, doctype, ptype='read', **_):
        self.assertIn(doctype, DOCTYPES)
        return doctype not in self.unreadable and any(
            p.get(ptype) and p['role'] in self.roles for p in DOCTYPES[doctype]['permissions'])

    def get_list(self, doctype, filters=None, fields=(), limit_page_length=20, **_):
        """`limit_page_length` as Frappe's: 0 is no limit. Every field and every filtered choice must exist."""
        known = {f['fieldname']: f for f in DOCTYPES.get(doctype, {'fields': []})['fields']}
        for field, wanted in (filters or {}).items() if doctype in DOCTYPES else ():
            wanted = wanted[1] if isinstance(wanted, list) else [wanted]
            if known[field]['fieldtype'] == 'Select':
                self.assertLessEqual(set(wanted), set(known[field]['options'].split('\n')), field)
        self.assertLessEqual(set(fields or ()) - {'name', 'user', 'parent', 'role'}, set(known) | set(fields)
                             if doctype not in DOCTYPES else set(known))
        out = [r for r in (self.read(doctype) if doctype in self.tables else [])
               if all(r.get(f) in (w[1] if isinstance(w, list) else [w]) for f, w in (filters or {}).items())]
        return [Row({f: r.get(f) for f in fields}) for r in out][:limit_page_length or None]

    def get_singles_dict(self, doctype, cast=False):
        if doctype in self.broken:
            raise RuntimeError('table lost')
        return dict(self.singles.get(doctype, {}))

    def add(self, doctype, **values):
        self.tables[doctype].append(Row(values, name=f'ROW-{len(self.tables[doctype])}', person_name=SECRET, title=SECRET,
                                        zone_label=SECRET, employee_name=SECRET, revoked_reason=SECRET, detail=SECRET))

    def stick(self, minutes_ago):
        now = time.time()
        self.cache[str(len(self.cache))] = {
            'id': '0' * 16, 'name': SECRET, 'code': 'A' * 24, 'status': 'waiting', 'address': '192.0.2.7',
            'first_seen': now - minutes_ago * 60, 'last_seen': now}

    @contextlib.contextmanager
    def deciding(self, approve=True, review=True):
        """The owning modules' own answers to "may this person decide it" (they have their own tests)."""
        from erpnext_drive_integrations.custom_hr import attendance_exception
        from erpnext_drive_integrations.phone_app import signup
        with mock.patch.object(signup, 'actions', autospec=True,
                               return_value=['approve', 'refuse'] if approve else ['refuse']), \
                mock.patch.object(attendance_exception, 'may_review', autospec=True, return_value=review):
            yield

    def queues(self):
        answer = self.console.needs_you()
        self.assertEqual({q['id'] for q in answer['queues']}, QUEUES)
        self.assertNotIn(SECRET, json.dumps(answer))
        self.assertNotIn(SECRET, json.dumps(self.logged))
        return answer, {q['id']: q for q in answer['queues']}


class NeedsYou(Site):
    def test_nothing_waits(self):
        answer, queues = self.queues()
        self.assertEqual(answer['read_at'], '2026-12-24 22:00:00')
        self.assertEqual(answer['failed'], [])
        for queue in answer['queues']:
            self.assertEqual(set(queue), {'id', 'title', 'count', 'oldest', 'critical', 'state', 'job'})
            self.assertEqual((queue['count'], queue['oldest'], queue['state']), (0, None, 'ok'), queue)

    def test_each_queue_counts_what_waits_oldest_first_and_empty_ones_last(self):
        self.add('Phone Sign-up Request', state='Identity confirmed', requested_at='2026-12-24 03:00:00')
        self.add('Phone Sign-up Request', state='Pending identity', requested_at='2026-12-01 03:00:00')
        self.add('System Alert', status='Open', severity='critical', first_seen='2026-12-22 08:00:00')
        self.add('System Alert', status='Open', severity='info', first_seen='2026-12-23 08:00:00')
        self.add('System Alert', status='Resolved', severity='critical', first_seen='2026-12-01 08:00:00')
        self.add('Field Site Zone', status='Approved', proposed_on='2026-12-01 08:00:00')
        self.stick(4)
        self.add('Field Attendance Exception', state='Under review', opened_at='2026-12-21 08:00:00')
        self.add('Field Attendance Exception', state='Closed', opened_at='2026-12-01 08:00:00')
        self.add('Field Face Phone', state='Revoked', revocation_lifted=0, revoked_at='2026-12-19 08:00:00.123456')
        self.add('Field Face Phone', state='Revoked', revocation_lifted=1, revoked_at='2026-12-01 08:00:00')
        self.singles['Phone App Settings'] = {'remind_hours': '9999'}
        with self.deciding():
            answer, queues = self.queues()
        self.assertEqual({k: q['count'] for k, q in queues.items()},
                         {'access': 1, 'alerts': 2, 'zones': 0, 'sticks': 1, 'exceptions': 1, 'settings': 1, 'removed': 1})
        self.assertEqual(queues['alerts']['critical'], 1)
        self.assertEqual(queues['removed']['oldest'], '2026-12-19 08:00:00')
        self.assertRegex(queues['sticks']['oldest'], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$')
        order = [q['id'] for q in answer['queues'] if q['id'] != 'sticks']  # its time is this computer's clock
        self.assertEqual(order, ['removed', 'exceptions', 'alerts', 'access', 'settings', 'zones'])

    def test_more_than_one_page_of_records_is_counted_whole(self):
        for _ in range(45):
            self.add('System Alert', status='Open', severity='info', first_seen='2026-12-22 08:00:00')
        self.assertEqual(self.queues()[1]['alerts']['count'], 45)

    def test_only_what_this_admin_may_decide_counts(self):
        self.add('Phone Sign-up Request', state='Identity confirmed', requested_at='2026-12-24 03:00:00')
        self.add('Field Attendance Exception', state='Open', opened_at='2026-12-21 08:00:00')
        with self.deciding(approve=False, review=False):
            queues = self.queues()[1]
        self.assertEqual((queues['access']['count'], queues['exceptions']['count']), (0, 0))

    def test_one_queue_that_fails_is_never_0_and_hides_no_other(self):
        self.add('System Alert', status='Open', severity='info', first_seen='2026-12-22 08:00:00')
        for doctype, name in (('Field Site Zone', 'zones'), ('Phone App Settings', 'settings'),
                              ('Field Face Settings', 'settings'), ('Phone App Settings Version', 'settings'),
                              ('Field Face Phone', 'removed'), ('Phone Sign-up Request', 'access'),
                              ('Field Attendance Exception', 'exceptions')):
            with self.subTest(doctype):
                self.broken, self.logged[:] = {doctype}, []
                self.frappe.local.response['code'] = 'left_by_a_refusal'
                answer, queues = self.queues()
                self.assertEqual(answer['failed'], [name])
                self.assertEqual((queues[name]['count'], queues[name]['state']), (None, 'failed'))
                self.assertEqual(queues['alerts']['count'], 1)
                self.assertEqual([q['id'] for q in answer['queues']][:2], ['alerts', name])
                self.assertEqual(self.frappe.local.response, {})
                self.assertEqual(self.logged[0], 'cleared')
                self.assertEqual((self.logged[1]['message'], self.logged[1]['defer_insert']),
                                 (f'{name}: RuntimeError', True))

    def test_a_settings_version_that_cannot_be_read_is_not_0(self):
        self.add('Phone App Settings Version', version=3, settings='')
        self.assertEqual(self.queues()[0]['failed'], ['settings'])

    def test_a_record_this_person_may_not_read_has_no_count_and_is_no_failure(self):
        self.unreadable = {'System Alert', 'Field Face Settings', 'Field Site Zone'}
        answer, queues = self.queues()
        for name in ('alerts', 'settings', 'zones'):
            self.assertEqual((queues[name]['count'], queues[name]['critical'], queues[name]['state']), (None, None, 'ok'))
        self.assertEqual(answer['failed'], [])

    def test_another_alert_role_gets_only_what_it_may_read(self):
        self.roles = {'Support'}
        self.conf['cloud_alerts'] = {'role': 'Support'}
        self.stick(4)
        answer, queues = self.queues()
        self.assertEqual({q['count'] for q in queues.values()}, {None})
        self.assertEqual(answer['failed'], [])

    def test_sticks_are_not_asked_from_the_control_server_and_are_unknown_when_not_set_up(self):
        from erpnext_drive_integrations.private_network import headscale
        self.stick(4)
        with mock.patch.object(headscale.Headscale, '_call', side_effect=AssertionError('asked')):
            self.assertEqual(self.queues()[1]['sticks']['count'], 1)
        self.conf.clear()
        self.assertEqual(self.queues()[1]['sticks']['count'], None)


class Who(Site):
    def test_nobody_else_gets_an_answer(self):
        self.assertEqual(self.console.needs_you.allowed, {'methods': ['GET']})  # no allow_guest: Frappe refuses a Guest
        self.assertEqual(self.console.job_map.allowed, {'methods': ['GET']})
        self.frappe.get_list = self.frappe.has_permission = mock.Mock(side_effect=AssertionError('read'))
        for user, roles, conf in (('Guest', {'System Manager'}, {}), (ADMIN, {'HR Manager'}, {}),
                                  (ADMIN, {'System Manager'}, {'cloud_features': {'admin_alerts': False}})):
            self.frappe.session.user, self.roles = user, roles
            self.conf.update(conf)
            for call in (self.console.needs_you, self.console.job_map):
                with self.subTest(user=user, roles=roles), self.assertRaises(self.frappe.PermissionError):
                    call()
                self.assertEqual(self.frappe.local.response.pop('code'), 'not_allowed')


class Map(Site):
    NETWORK = {'base_url': 'https://vpn.example.com', 'api_key': 'hs_' + 'k' * 40}

    def jobs(self):
        groups = self.console.job_map()['groups']
        self.assertEqual([g['id'] for g in groups], GROUPS)
        return {j['id']: j for g in groups for j in g['jobs']}

    def test_the_shape(self):
        for group in self.console.job_map()['groups']:
            self.assertEqual(set(group), {'id', 'title', 'subtitle', 'jobs'})
            for job in group['jobs']:
                self.assertEqual(set(job), {'id', 'title', 'note', 'where', 'url', 'badge'})

    def test_the_admin_gets_every_link_there_is(self):
        self.conf['cloud_private_network'] = self.NETWORK
        self.assertEqual({k: j['url'] for k, j in self.jobs().items()},
                         {j['id']: j['url'] for _, _, _, group in jobs.GROUPS for j in group})

    def test_a_page_that_is_not_set_up_here_has_no_link(self):
        self.conf.clear()
        found = self.jobs()
        self.assertEqual((found['network']['url'], found['sticks']['url']), (None, None))
        self.assertEqual(found['admin_alerts']['url'], '/admin-alerts')

    def test_the_refusal_tells_the_admin_the_truth_when_the_alerts_are_off(self):
        self.roles = {'Employee'}
        with self.assertRaisesRegex(self.frappe.PermissionError, '^Only the admin can do this.$'):
            self.console.job_map()
        self.roles, self.conf['cloud_features'] = {'System Manager'}, {'admin_alerts': False}
        for call in (self.console.job_map, self.console.needs_you):
            with self.assertRaisesRegex(self.frappe.PermissionError, '^This page works together with the admin alerts, and these are '
                                        'switched off on the server. Ask the person who looks after the server to switch them on.$'):
                call()

    def test_a_person_without_the_right_gets_the_map_without_those_links(self):
        self.roles = {'Support'}
        self.conf['cloud_alerts'] = {'role': 'Support'}
        self.assertEqual({k for k, j in self.jobs().items() if j['url']}, {'admin_alerts'})

    def test_the_built_in_account_gets_no_link_to_the_pages_that_refuse_it(self):
        self.frappe.session.user = 'Administrator'
        found = self.jobs()
        self.assertEqual([found[k]['url'] for k in ('people', 'settings', 'setting_change', 'history')], [None] * 4)

    def test_a_menu_that_cannot_be_read_costs_only_its_links(self):
        from erpnext_drive_integrations.private_network import desk
        with mock.patch.object(desk, 'entries', side_effect=RuntimeError(SECRET)):
            found = self.jobs()
        self.assertIsNone(found['sticks']['url'])
        self.assertEqual(found['admin_alerts']['url'], '/admin-alerts')
        self.assertEqual(self.logged[0]['message'], 'job map: RuntimeError')


class Table(unittest.TestCase):
    ALL = [job for _, _, _, group in jobs.GROUPS for job in group]
    # Pages of this same change (www/admin-console.html) and of P364 part 2 (www/admin-computer.html).
    def test_eight_groups_and_every_job_once(self):
        self.assertEqual([g[0] for g in jobs.GROUPS], GROUPS)
        self.assertEqual(len({j['id'] for j in self.ALL}), len(self.ALL))

    def test_every_link_leads_somewhere_in_this_repository(self):
        rules = set(re.findall(r"""["']from_route["']\s*:\s*["']([^"'<]+)["']""",
                               '\n'.join(p.read_text(encoding='utf-8') for p in APP.glob('*/hooks.py'))))
        pages = {'/' + p.stem for p in (APP / 'www').glob('*.html')}
        self.assertIn('/admin-alerts', rules)
        for job in self.ALL:
            with self.subTest(job['id']):
                if job['where'] == jobs.DESK:
                    if job['doctype']:
                        self.assertFalse(DOCTYPES[job['doctype']].get('istable'))
                        self.assertEqual(job['url'], jobs.desk_url(job['doctype']))
                elif job['where'] in (jobs.PAGE, jobs.CONSOLE):
                    self.assertIn(job['url'].split('#')[0], rules | pages)
                    self.assertEqual(job['where'] == jobs.CONSOLE, job['url'].startswith('/admin-console#/'))
                else:
                    self.assertIn(job['where'], (jobs.KEY_PHONE, jobs.NOT_READY))

    def test_a_desk_link_is_written_as_every_other_desk_link(self):
        from erpnext_drive_integrations.notifications import rules
        self.assertEqual(jobs.desk_url('Field Site') + '/A', rules.desk_path('Field Site', 'A'))

    def test_what_is_done_on_the_phone_or_not_built_has_no_link_and_says_so(self):
        for job in self.ALL:
            if job['where'] in (jobs.KEY_PHONE, jobs.NOT_READY):
                self.assertIsNone(job['url'], job['id'])
                self.assertTrue(job['badge'], job['id'])
        self.assertEqual([j['id'] for j in self.ALL if j['where'] == jobs.NOT_READY], ['delegation', 'person_phone', 'screen_help'])


class Links(Site):
    def test_every_queue_leads_to_a_job_of_the_map(self):
        ids = {job['id'] for job in Table.ALL}
        self.assertEqual({q[0] for q in self.console.QUEUES}, QUEUES)
        self.assertLessEqual({q[2] for q in self.console.QUEUES}, ids)

    def test_no_settings_record_that_the_key_phone_guards_is_linked_in_the_desk(self):
        from erpnext_drive_integrations.custom_hr import admin_phone
        guarded = {page[0] for page in admin_phone.pages().values()}
        self.assertIn('Phone App Settings', guarded)
        self.assertEqual(guarded & {j['doctype'] for j in Table.ALL}, set())


if __name__ == '__main__':
    unittest.main()
