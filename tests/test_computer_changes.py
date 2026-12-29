"""Admin work on a computer (P364): the real calls of `custom_hr.api`, `computer_changes`, `admin_phone.change_setting`,
the request log, the guard with its signature check and the sign-in registry, on the fake site of
`test_presence_gates`. The database is a few small tables that are put back when a request is refused.

The numbers T1 to T15 are the threats of the design (#225, 22 December 2026). These checks fail if anything a computer calls changes a setting; if
a change is saved without the same person's key phone, its signature, a check-in or the computer sign-in still live; if
it can be saved twice, late, after the setting changed, or with anything but what the phone was shown; if the QR code
holds more than the one-time ID; or if "Not me" is not told to the owner.
"""
import copy
import datetime
import importlib
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_admin_phone_jobs as jobs  # noqa: E402  (its fake people; imported as a module so its tests run once, there)
import test_presence_gates as gates  # noqa: E402

fake = gates.fake
for _name in ('UniqueValidationError', 'QueryDeadlockError', 'QueryTimeoutError', 'RateLimitExceededError'):
    if not hasattr(fake, _name):
        setattr(fake, _name, type(_name, (Exception,), {}))
if 'frappe.rate_limiter' not in sys.modules:
    sys.modules['frappe.rate_limiter'] = types.ModuleType('frappe.rate_limiter')
    sys.modules['frappe.rate_limiter'].rate_limit = lambda **_: (lambda fn: fn)
for _name, _value in (('nowdate', lambda: str(gates.NOW[0].date())), ('cint', lambda v: int(v or 0)),
                      ('getdate', lambda v=None: gates.utils.get_datetime(v or gates.NOW[0]).date())):
    if not hasattr(gates.utils, _name):
        setattr(gates.utils, _name, _value)

from erpnext_drive_integrations.custom_hr import (  # noqa: E402
    access, admin_phone, api, app_release, app_settings, computer_changes, late_save, presence,
    presence_rules as rules, request_log)
from erpnext_drive_integrations.portal import mobile, sso  # noqa: E402

ADMIN, ADMIN2, PERSON = jobs.ADMIN, jobs.ADMIN2, jobs.PERSON
CHANGE, LOG = computer_changes.DOCTYPE, request_log.LOG
PAGE, KEY, REASON = 'app', 'remind_hours', 'people need more time'
METHOD = 'erpnext_drive_integrations.custom_hr.api.admin_setting_set'
RID = 'p364-request-{:08d}'.format
KEYS = {ADMIN: gates.key_pair(), ADMIN2: gates.key_pair()}

NOT_HERE = 'Security settings cannot be changed from a computer. Change it on your key phone.'


class Page(dict):
    """A settings page: the values the database holds; `save` writes them, `validate` is the page's own check."""

    def __init__(self, site):
        super().__init__(site.values)
        self.site = site

    def set(self, key, value):
        self[key] = value

    def validate(self):
        self.site.validated += 1
        if not str(self.get(KEY) or '1').isdigit() or not 1 <= int(self.get(KEY) or 1) <= 24:
            raise fake.ValidationError('The hours must lie between 1 and 24.')
        self[KEY] = int(self.get(KEY) or 2)

    def save(self, **_):
        self.validate()
        self.site.saves += 1
        self.site.values.update(self)


class Computer(jobs.Jobs):
    def setUp(self):
        self.values = {KEY: '3', 'computer_change_minutes': '5'}
        self.tables = {CHANGE: {}, LOG: {}}
        self.saves = self.validated = self.number = 0
        self.busy, self.ahead, self.migrated = None, datetime.timedelta(0), True
        super().setUp()
        self.page = self.values  # what Jobs' tabSingles read answers from
        self.told, self.alerts = [], []
        for patch in (
                mock.patch.dict(gates.SETTINGS, {'computer_change_minutes': 5, 'computer_change_keep_days': 30,
                                               'decision_web_view_unsigned': 'no'}),
                mock.patch.object(fake, 'get_single', side_effect=lambda doctype: Page(self)),
                mock.patch.object(fake.db, 'set_value', side_effect=self.set_value),
                mock.patch.object(fake.db, 'delete', create=True, side_effect=self.delete),
                mock.patch.object(fake.db, 'rollback', side_effect=self.put_back),
                mock.patch.object(fake.db, 'commit', side_effect=self.keep),
                mock.patch.object(jobs.signin_service, 'phone_public_key', side_effect=lambda user: KEYS[user][1]),
                mock.patch.object(app_release, 'qr_svg', side_effect=self.qr),
                mock.patch.object(app_settings, 'tell_owners',
                                  side_effect=lambda title, detail: self.told.append((title, detail)) or 1),
                mock.patch.object(app_settings, 'alert',
                                  side_effect=lambda *a, **k: self.alerts.append((a, k))),
                mock.patch.object(late_save, '_zone', return_value='UTC'),
                # The real time. The site's clock (`gates.NOW`) shows it plus the zone's hours (`zone`).
                mock.patch.object(computer_changes, '_utc_now', create=True, side_effect=lambda: gates.NOW[0] - self.ahead),
                mock.patch.object(fake.db, 'has_column', create=True, side_effect=lambda doctype, column: self.migrated),
                mock.patch.object(fake, 'enqueue', side_effect=self.queued),
                mock.patch.object(access, 'is_owner', side_effect=lambda user=None: self.owner)):
            patch.start()
            self.addCleanup(patch.stop)
        self.drawn, self.tried = [], []
        fake.db.employees[ADMIN2] = 'EMP-BOSS'
        self.computer(ADMIN)
        self.keep()

    # ---------- the small database ----------
    def keep(self):
        self.kept = copy.deepcopy((self.tables, self.values, self.records))

    def put_back(self):
        tables, values, records = copy.deepcopy(self.kept)
        self.tables = tables
        self.values.clear()
        self.values.update(values)
        self.records[:] = records

    def get_doc(self, *args, **_):
        if isinstance(args[0], dict) and args[0]['doctype'] in self.tables:
            return self.new_row(args[0])
        return super().get_doc(*args)

    def new_row(self, values):
        table, site = self.tables[values['doctype']], self
        doc = types.SimpleNamespace(flags=types.SimpleNamespace(), name=None)

        def insert(ignore_permissions=False):
            assert doc.flags.field_service is True, 'only the service writes this'
            unique = 'request_id' if values['doctype'] == LOG else None
            for row in table.values():
                if (unique and row[unique] == values[unique]) or (
                        not unique and (row['public_id'] == values['public_id'] or row['open_key'] == values['open_key'])):
                    raise fake.UniqueValidationError('duplicate')
            site.number += 1
            doc.name = f'ROW-{site.number}'
            table[doc.name] = gates.Bag(values, name=doc.name, creation=gates.NOW[0], outcome=None) \
                if values['doctype'] == LOG else gates.Bag(values, name=doc.name, creation=gates.NOW[0])
            return doc
        doc.insert = insert
        return doc

    def rows(self, doctype, filters):
        filters = {'name': filters} if isinstance(filters, str) else filters
        found = []
        for row in self.tables[doctype].values():
            for key, want in filters.items():
                if isinstance(want, (list, tuple)):
                    if not (row.get(key) in want[1] if want[0] == 'in' else row.get(key) < want[1]):
                        break
                elif row.get(key) != want:
                    break
            else:
                found.append(row)
        return found

    def get_value(self, doctype, filters, field=None, as_dict=False, for_update=False, **_):
        if doctype in self.tables:
            if for_update and self.busy:
                raise self.busy
            found = self.rows(doctype, filters)
            return copy.copy(found[0]) if found else None
        return super().get_value(doctype, filters, field)

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        if doctype in self.tables:
            self.tables[doctype][name].update(field)

    def delete(self, doctype, filters):
        for row in self.rows(doctype, filters):
            del self.tables[doctype][row.name]

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **more):
        if doctype in self.tables:
            return [r[pluck] for r in self.rows(doctype, filters)]
        return super().get_all(doctype, filters, fields, pluck, **more)

    def qr(self, text, title=''):
        self.drawn.append((text, title))
        return '<svg/>'

    def queued(self, method, queue=None, enqueue_after_commit=True, **kwargs):
        """The job of a refused try; it runs whatever becomes of the request (the test runs it itself)."""
        if method.endswith('.record_tried'):
            assert enqueue_after_commit is False, 'a refused request never commits'
            return self.tried.append(kwargs)
        return gates.enqueue(method, queue, enqueue_after_commit, **kwargs)

    # ---------- who calls ----------
    def computer(self, user, device='qr', sid=None):
        """A request from a computer's signed-in browser."""
        fake.local.headers = {}
        self.sign_in(device, user=user, sid=sid or f'c-{user}')

    def back_to(self, user, sid=None):
        fake.session = gates.Bag(user=user, sid=sid or f'c-{user}')
        fake.local.headers = {}
        self.forget_device()

    def phone(self, user=ADMIN):
        """A request from the app on the key phone: its token, checked by the gateway rules."""
        self.forget_device()
        fake.session = gates.Bag(user=user, sid='token')
        fake.local.headers = {}
        fake.local.cloud_native_binding = gates._Row(device='phone', browser=f'phone-{user}-0123456789', created=1764652000)

    def sign(self, body, request_id, method=METHOD, signer=None, by=None):
        for name in ('p172_passed', presence.SIGNED_DECISION_LOCAL, presence.SIGNED_AGE_LOCAL, presence.DECIDES_LOCAL):
            if hasattr(fake.local, name):
                delattr(fake.local, name)
        raw = json.dumps(body).encode()
        user = fake.session.user
        document, signature = gates.signed((signer or KEYS[user])[0], rules.DECISION, dict(
            user=by or user, method=method, request_id=request_id, body_sha256=rules.body_digest(raw),
            signed_at=gates.NOW[0].isoformat(), clock_offset_s=0))
        fake.local.request = types.SimpleNamespace(path='/api/method/' + method, method='POST', get_data=lambda: raw)
        fake.local.headers = {rules.DECISION_HEADER: f'{document}.{signature}', 'X-Request-ID': request_id,
                              'X-App-Version': '9.9.9'}
        fake.local.form_dict = gates.Bag(body)

    # ---------- one request ----------
    def request(self, call, *args, **kwargs):
        """One request as Frappe carries it out: kept when it answers, all of it put back when it is refused."""
        fake.local.response = {}
        self.keep()
        try:
            answer = call(*args, **kwargs)
        except Exception:
            self.put_back()
            raise
        self.keep()
        return answer

    def turned_away(self, code, call, *args, **kwargs):
        with self.assertRaises(Exception) as caught:
            self.request(call, *args, **kwargs)
        self.assertEqual(fake.local.response.get('code'), code, repr(caught.exception))
        return str(caught.exception)

    def start(self, value='5', key=KEY, page=PAGE, reason=REASON):
        return self.request(api.computer_change_start, page, key, value, reason)

    def body(self, change, **other):
        return dict(dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3', computer_request=change), **other)

    def confirm(self, change, request_id=RID(1), signer=None, **other):
        body = self.body(change, **other)
        self.sign(body, request_id, signer=signer)
        return self.request(api.admin_setting_set, **body)

    def confirm_refused(self, code, change, request_id=RID(1), signer=None, **other):
        fake.local.response = {}
        with self.assertRaises(Exception) as caught:
            self.confirm(change, request_id, signer, **other)
        self.assertEqual(fake.local.response.get('code'), code, repr(caught.exception))
        self.assertEqual((self.values[KEY], self.saves), ('3', 0), 'nothing was changed')
        return str(caught.exception)

    def row(self, change):
        return self.rows(CHANGE, {'public_id': change})[0]

    def later(self, **delta):
        gates.NOW[0] += datetime.timedelta(**delta)


for _name in [n for n in dir(jobs.Jobs) if n.startswith('test')]:
    setattr(Computer, _name, None)  # the fake people of Jobs are used here; its own tests run once, there


class TheWholeWay(Computer):
    def test_started_on_the_computer_saved_by_the_phone_once(self):
        started = self.start()
        self.assertEqual((started['before'], started['value'], started['expires_in_s'], self.values[KEY], self.saves),
                         ('3', '5', 300, '3', 0))
        self.phone()
        shown = self.request(api.computer_change, started['change'])
        self.assertEqual((shown['page'], shown['key'], shown['before'], shown['value'], shown['reason']),
                         (PAGE, KEY, '3', '5', REASON))
        self.assertEqual(shown['label'], app_settings.BY_KEY[KEY].label)
        self.assertEqual(shown['started_at'], str(gates.NOW[0]))  # T2: when and from which sign-in, for "Not me"
        self.assertRegex(shown['computer_signed_in_at'], r'\A\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\Z')
        self.assertEqual(self.confirm(started['change']),
                         {'code': 'done', 'page': PAGE, 'key': KEY, 'value': 5, 'request_id': RID(1)})
        self.assertEqual((self.values[KEY], self.saves), (5, 1))
        self.back_to(ADMIN)
        self.assertEqual({k: v for k, v in self.request(api.computer_change_status, started['change']).items()
                          if k in ('state', 'because')}, {'state': 'done', 'because': 'saved'})

    def test_the_record_says_who_what_when_from_which_computer_on_which_phone(self):
        change = self.start()['change']
        self.later(minutes=1)
        self.phone()
        self.confirm(change)
        row = self.row(change)
        self.assertEqual((row.user, row.state, row.closed_because, row.phone_mark, row.saved_request_id, row.closed_at),
                         (ADMIN, 'Done', 'saved', f'phone-{ADMIN}-0123456789'[:12], RID(1), gates.NOW[0]))
        self.assertEqual(row.computer_mark, sso.digest(f'c-{ADMIN}')[:12])
        self.assertIsNone(row.open_key)
        log, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertEqual((log['user'], log['subject']), (ADMIN, f'admin-phone: setting {PAGE}.{KEY}: 3 -> 5'))
        for part in (row.computer_mark, row.phone_mark, REASON, 'Started on the computer signed in at 2',
                     'confirmed on the key phone signed in at 2025-12-02'):
            self.assertIn(part, log['content'])


class TheComputerChangesNothing(Computer):
    """The main promise: what a stolen or left-open computer session can do."""

    def test_the_people_come_without_their_sign_in_names(self):
        found = self.request(api.computer_list, 'people')
        self.assertTrue(found['items'])
        for each in found['items']:
            self.assertEqual(set(each), {'full_name', 'enabled', 'roles', 'admin', 'own'})
            self.assertIsNone(each['full_name'], 'the fake accounts are named by their address: never shown')
        with mock.patch.object(fake, 'get_all', lambda doctype, *a, **k: [
                {'name': PERSON, 'full_name': 'Person One', 'enabled': 1}] if doctype == 'User' else []):
            found = self.request(api.computer_list, 'people')
        self.assertEqual([each['full_name'] for each in found['items']], ['Person One'])

    def test_the_settings_that_hold_accounts_come_without_their_sign_in_names(self):
        for key in ('hr_link_trusted_users', 'speed_record_people_off'):
            self.values[key] = f'{PERSON}\ngone@site.example'
        found = {i['key']: i for each in self.request(api.computer_list, 'settings', page='app')['pages'] for i in each['items']}
        for key in ('hr_link_trusted_users', 'speed_record_people_off'):
            self.assertEqual((found[key]['value'], found[key]['may_change']), ('Name not known\nName not known', False))

    def test_every_computer_call_leaves_every_setting_as_it_was(self):
        before = dict(self.values)
        people = {name: [r.role for r in doc.roles] for name, doc in self.users.items()}
        self.request(api.computer_list, 'settings')
        self.request(api.computer_list, 'people', search='x')
        for _round in range(3):
            change = self.start()['change']
            self.request(api.computer_change_status, change)
            self.request(api.computer_change_cancel, change)
            self.request(api.computer_change_status, change)
        self.start('9')
        self.assertEqual((self.values, self.saves), (before, 0))
        self.assertGreater(self.validated, 0, 'the value was tried on a copy')
        self.assertEqual(people, {name: [r.role for r in doc.roles] for name, doc in self.users.items()})
        self.assertEqual([r for r in self.records if r['doctype'] == 'Activity Log'], [])

    def test_the_computer_calls_are_all_the_ones_there_are(self):
        """A new computer call must be added to the test above."""
        self.assertEqual({n for n in dir(api) if n.startswith('computer_') and n != 'computer_changes'},
                         {'computer_list', 'computer_change_start', 'computer_change_status', 'computer_change_cancel',
                          'computer_change', 'computer_change_stop'})

    def test_the_computer_cannot_confirm_what_it_started(self):
        change = self.start()['change']
        body = self.body(change)
        self.turned_away('phone_only', api.admin_setting_set, **body)
        self.turned_away('phone_only', api.computer_change, change)
        self.turned_away('phone_only', api.computer_change_stop, change)
        self.back_to(ADMIN)
        self.sign(body, RID(2))  # even with the person's own signature beside it
        self.turned_away('phone_only', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.saves), ('3', 0))

    def test_what_changes_something_is_never_a_link(self):
        """T13: a page elsewhere can only make a browser open a link; Frappe checks the token of every POST."""
        source = Path(api.__file__).read_text(encoding='utf-8')
        for name, method in (('computer_change_start', 'POST'), ('computer_change_cancel', 'POST'),
                             ('computer_change_stop', 'POST'), ('computer_list', 'GET'),
                             ('computer_change_status', 'GET'), ('computer_change', 'GET')):
            found = re.search(r"@frappe\.whitelist\((.*)\)\n(?:@.*\n)*def " + name + r'\(', source)
            self.assertEqual(found.group(1), f"methods=['{method}']", name)


class WhichComputer(Computer):
    def test_only_a_computer_signed_in_by_the_key_phone(self):
        for device in ('tablet', 'apple', 'phone', None, 'laptop'):
            self.computer(ADMIN, device, sid=f'd-{device}')
            self.turned_away('computer_only', api.computer_list, 'settings')
            self.turned_away('computer_only', api.computer_change_start, PAGE, KEY, '5', REASON)

    def test_an_app_token_an_api_key_and_a_password_session_are_no_computer(self):
        self.phone()
        self.turned_away('computer_only', api.computer_list, 'settings')
        self.back_to(ADMIN)
        fake.local.headers = {'Authorization': 'token a:b'}
        self.turned_away('computer_only', api.computer_list, 'settings')
        self.back_to(ADMIN, sid='never-signed-in-by-the-service')
        self.turned_away('computer_only', api.computer_list, 'settings')

    def test_only_the_admin(self):
        self.computer(PERSON)
        self.turned_away('not_allowed', api.computer_list, 'settings')
        self.users['Administrator'] = jobs.UserDoc('Administrator', ['System Manager'])
        self.computer('Administrator')
        self.turned_away('not_allowed', api.computer_list, 'settings')

    def test_a_long_forgotten_computer_must_sign_in_again(self):
        with mock.patch('time.time', return_value=sso.time.time() + 4 * 3600 - 60):
            self.request(api.computer_list, 'settings')
        with mock.patch('time.time', return_value=sso.time.time() + 4 * 3600 + 60):
            self.turned_away('sign_in_again', api.computer_list, 'settings')

    def test_only_the_lists_agreed(self):
        for name in ('face_phones', 'blocked_tablets', 'users', None):
            self.turned_away('list_unknown', api.computer_list, name)

    def test_security_settings_are_read_only_for_everyone(self):
        items = {i['key']: i for p in self.request(api.computer_list, 'settings', page='app')['pages'] for i in p['items']}
        self.assertFalse(items['computer_change_minutes']['may_change'])
        self.assertTrue(items[KEY]['may_change'])
        for self.owner in (False, True):
            self.assertEqual(NOT_HERE, self.turned_away(
                'owner_only', api.computer_change_start, 'app', 'computer_change_minutes', '10', REASON))
        self.assertEqual(self.tables[CHANGE], {})

    def test_the_minutes_are_the_owners(self):
        setting = app_settings.BY_KEY['computer_change_minutes']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only, setting.phone),
                         (5, 2, 10, True, False))

    def test_the_code_and_the_session_are_read_by_no_role(self):
        """Frappe answers a field above permlevel 0 (in a form, a list, a report or a filter) only to a role with a
        permission row at that level. Here there is none, so an admin never sees another admin's code or session."""
        path = gates.ROOT / 'erpnext_drive_integrations/custom_hr/doctype/computer_change_request/computer_change_request.json'
        doctype = json.loads(path.read_text(encoding='utf-8'))
        levels = {f['fieldname']: f.get('permlevel', 0) for f in doctype['fields']}
        self.assertEqual({k: v for k, v in levels.items() if v}, dict(public_id=1, computer_session=1, open_key=1))
        self.assertEqual([(p['role'], p.get('permlevel', 0)) for p in doctype['permissions']], [('System Manager', 0)])
        self.assertFalse(doctype.get('track_changes'), 'a version would show the values to everyone who reads the row')


class WhatIsAsked(Computer):
    def test_a_wrong_value_no_reason_and_no_difference(self):
        self.assertIn('between 1 and 24', self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, '99', REASON))
        self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, {'a': 1}, REASON)
        self.turned_away('setting_invalid', api.computer_change_start, PAGE, KEY, '5' * 5000, REASON)
        self.turned_away('reason_needed', api.computer_change_start, PAGE, KEY, '5', ' ')
        self.turned_away('nothing_to_change', api.computer_change_start, PAGE, KEY, '3', REASON)
        self.turned_away('page_unknown', api.computer_change_start, 'none', KEY, '5', REASON)
        self.turned_away('setting_unknown', api.computer_change_start, PAGE, 'none', '5', REASON)
        self.assertEqual(self.tables[CHANGE], {})

    def test_without_a_drawn_code_nothing_waits(self):
        with mock.patch.object(app_release, 'qr_svg', return_value=None):
            self.turned_away('qr_unavailable', api.computer_change_start, PAGE, KEY, '5', REASON)
        self.assertEqual(self.tables[CHANGE], {})

    def test_the_code_holds_only_a_random_id(self):
        """T7: a photo of the code shows no setting, value or name, and opens nothing by itself."""
        ids = [self.start(value)['change'] for value in ('5', '6', '7')]
        self.assertEqual(len(set(ids)), 3)
        for (text, title), change in zip(self.drawn, ids):
            self.assertEqual(text, 'ERP-CHANGE:1:' + change)
            self.assertRegex(change, r'\A[A-Za-z0-9_-]{22}\Z')  # 128 bits
            self.assertNotIn('http', text + title)

    def test_one_waiting_change_a_person(self):
        """T8: two computers, or two tabs: the newest counts, the older code is dead."""
        first = self.start()['change']
        self.computer(ADMIN, sid='second-computer')
        second = self.start('6')['change']
        self.assertEqual((self.row(first).state, self.row(first).closed_because), ('Cancelled', 'replaced'))
        self.phone()
        self.turned_away('change_gone', api.computer_change, first)
        self.confirm_refused('change_gone', first)
        self.assertEqual(self.request(api.computer_change, second)['value'], '6')

    def test_two_starts_at_the_same_moment(self):
        self.start()
        with mock.patch.object(fake, 'get_all', side_effect=lambda *a, **k: []):  # the other one's row is not seen yet
            self.turned_away('in_progress', api.computer_change_start, PAGE, KEY, '6', REASON)
        self.assertEqual(len(self.tables[CHANGE]), 1)

    def test_status_and_cancel_are_for_the_computer_that_started_it(self):
        change = self.start()['change']
        self.computer(ADMIN2)
        for call in (api.computer_change_status, api.computer_change_cancel):
            self.turned_away('change_unknown', call, change)
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_cancel, change)['state'], 'cancelled')
        self.phone()
        self.confirm_refused('change_gone', change)

    def test_a_second_computer_of_the_same_person(self):
        """T8: signing in on a second computer ends the first (P172), so its waiting change is dead too."""
        change = self.start()['change']
        self.computer(ADMIN, sid='second-computer')
        for call in (api.computer_change_status, api.computer_change_cancel):
            self.turned_away('change_unknown', call, change)
        self.phone()
        self.confirm_refused('computer_signed_out', change)


    def test_the_phone_shows_and_signs_the_reason_as_stored(self):
        """T6: Frappe cleans markup out of a text when it saves it (stood in for here). The computer is answered the
        stored reason, and the phone shows and signs that one. Showing it as text is their pull requests' work."""
        real = self.new_row

        def cleaned(values):
            if values['doctype'] == CHANGE:
                values = dict(values, reason=re.sub(r'<[^>]+>', '', values['reason']))
            return real(values)
        with mock.patch.object(self, 'new_row', side_effect=cleaned):
            started = self.start(reason='<b onclick="x">approved</b> by me')
        self.assertEqual(started['reason'], 'approved by me')
        self.phone()
        self.assertEqual(self.request(api.computer_change, started['change'])['reason'], 'approved by me')
        self.assertEqual(self.confirm(started['change'], reason='approved by me')['code'], 'done')

    def test_what_cannot_be_seen_is_refused(self):
        """T6: a mark that turns the writing direction, an invisible character or a line break could make the phone show
        something else than what is saved."""
        for bad in ('\u202e', '\u200f', '\u2066', '\u200b', '\ufeff', '\x00', '\x1b', '\t', '\u2028', '\n', '\r\n', '\x85'):
            with self.subTest(character=ascii(bad)):
                self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, '5', f'more{bad}time for all')
                if bad != '\n':  # a list setting has one item per line
                    self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, f'5{bad}5', REASON)
        for filler in ('\u3164', '\u2800', '\u1160'):
            self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, '5', f'more{filler}time for all')
            self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, f'5{filler}', REASON)
        self.assertEqual(self.tables[CHANGE], {})
        self.start(reason='more time for all, Café à côté: 5 %')

    def test_a_reason_in_an_indian_script_keeps_its_joiners(self):
        """A joiner right after a virama is part of how a word is written; anywhere else, and in a value, it is hidden."""
        virama = {'Telugu': '\u0c15\u0c4d', 'Hindi': '\u0915\u094d', 'Kannada': '\u0c95\u0ccd', 'Malayalam': '\u0d28\u0d4d'}
        for script, letters in virama.items():
            for joiner in ('\u200c', '\u200d'):
                with self.subTest(script=script, joiner=ascii(joiner)):
                    reason = f'more time {letters}{joiner}{letters[0]} for all'
                    self.assertEqual(self.start(reason=reason)['reason'], reason)
                    for bad in (f'more time {letters}{joiner}{joiner} for all', f'more time {letters[0]}{joiner} for all',
                                f'more time{joiner} for all', f'{joiner}more time for all'):
                        self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, '5', bad)
                    self.turned_away('text_not_allowed', api.computer_change_start, PAGE, KEY, f'{letters}{joiner}', REASON)


class AnHrHead(Computer):
    """An HR Head answers for one personal record this way (owner, 27 December 2026; personal_window.py), and does nothing else here."""
    HEAD, ROLES = 'hema@x', ['HR Manager']

    def setUp(self):
        super().setUp()
        self.users[self.HEAD] = jobs.UserDoc(self.HEAD, self.ROLES)
        fake.db.employees[self.HEAD] = 'EMP-HEMA'
        patch = mock.patch.dict(KEYS, {self.HEAD: gates.key_pair()})
        patch.start()
        self.addCleanup(patch.stop)
        self.computer(self.HEAD)
        self.keep()

    def begun(self, page):
        user, record = computer_changes.require_admin_computer(heads=True, owner=True)
        return self.request(computer_changes.keep, user, record, page, 'CASE-1', '', 'Anna: SLIP-1', REASON)['change']

    def test_no_list_and_no_setting(self):
        self.turned_away('not_allowed', api.computer_list, 'settings')
        self.turned_away('not_allowed', api.computer_list, 'people')
        self.turned_away('not_allowed', api.computer_change_start, PAGE, KEY, '5', REASON)

    def test_the_answer_for_a_record_goes_the_whole_way(self):
        from erpnext_drive_integrations.custom_hr import personal_window
        change, answered = self.begun('personal_data'), []
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'waiting')
        self.phone(self.HEAD)
        with mock.patch.object(personal_window, 'about', lambda row: ('Personal Data Case', '', None)), \
                mock.patch.object(personal_window, 'approve', lambda row, user, note: answered.append((row.setting_key, user)) or {'code': 'done'}):
            self.assertEqual(self.request(api.computer_change, change)['value'], 'Anna: SLIP-1')
            self.confirm(change, page='personal_data', key='CASE-1', value='Anna: SLIP-1', before='')
        self.assertEqual(answered, [('CASE-1', self.HEAD)])

    def test_nothing_else_is_shown_or_confirmed(self):
        for page in (PAGE, 'desktop_updates', *(() if self.owner else ('full_rights',))):   # started while they were an administrator
            self.computer(self.HEAD)
            change = self.begun(page)
            self.phone(self.HEAD)
            self.turned_away('not_allowed', api.computer_change, change)
            self.confirm_refused('not_allowed', change, page=page, key='CASE-1', value='Anna: SLIP-1', before='')


class AnOwnerWhoIsNoAdministrator(AnHrHead):
    """The owner opens a window this way, and does nothing else here either."""
    ROLES = ['Employee']

    def setUp(self):
        super().setUp()
        self.owner = True

    def test_the_yes_to_full_rights_is_the_owners(self):
        from erpnext_drive_integrations.custom_hr import full_rights
        with mock.patch.object(full_rights, 'about', lambda row: ('Full Rights Window', '', None)), \
                mock.patch.object(full_rights, 'approve', lambda row, user, note: {'code': 'done'}):
            change = self.begun('full_rights')
            self.phone(self.HEAD)
            self.assertEqual(self.request(api.computer_change, change)['page'], 'full_rights')
            self.confirm(change, page='full_rights', key='CASE-1', value='Anna: SLIP-1', before='')

    def test_without_being_the_owner_nothing_starts(self):
        self.owner = False
        self.turned_away('not_allowed', computer_changes.require_admin_computer, True, True)


class AHeadOfADepartment(AnHrHead):
    """The head says yes to a team from outside this way (P414, owner, 28 December 2026), and does nothing else here."""
    ROLES, heads = ['Employee'], True

    def setUp(self):
        from erpnext_drive_integrations.custom_hr import installed
        patch = mock.patch.object(installed, 'heads', lambda: {self.HEAD: {'Accounts'}} if self.heads else None)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()

    def begun(self, page):
        user, record = computer_changes.require_admin_computer(outside=True)
        return self.request(computer_changes.keep, user, record, page, 'CASE-1', '', 'Anna: SLIP-1', REASON)['change']

    def test_the_answer_for_a_record_goes_the_whole_way(self):
        change, answered = self.begun('outside_access'), []
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'waiting')
        self.phone(self.HEAD)
        service = types.SimpleNamespace(about=lambda row: ('Outside Access', '', None),
                                        approve=lambda row, user, note: answered.append((row.setting_key, user)) or {'code': 'done'})
        with mock.patch.object(computer_changes, '_carrier', lambda page: {'outside_access': service}[page]):
            self.assertEqual(self.request(api.computer_change, change)['label'], 'Outside Access')
            self.confirm(change, page='outside_access', key='CASE-1', value='Anna: SLIP-1', before='')
        self.assertEqual(answered, [('CASE-1', self.HEAD)])

    def test_nothing_else_is_shown_or_confirmed(self):
        super().test_nothing_else_is_shown_or_confirmed()
        self.computer(self.HEAD)
        change = self.begun('personal_data')
        self.phone(self.HEAD)
        self.turned_away('not_allowed', api.computer_change, change)
        self.confirm_refused('not_allowed', change, page='personal_data', key='CASE-1', value='Anna: SLIP-1', before='')

    def test_no_setting_from_the_phone_either(self):
        self.phone(self.HEAD)
        body = dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3')
        self.sign(body, RID(7))
        self.turned_away('not_allowed', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.saves), ('3', 0))

    def test_a_head_no_longer(self):
        change = self.begun('outside_access')
        self.heads = False
        self.turned_away('not_allowed', api.computer_change_status, change)
        self.phone(self.HEAD)
        with self.assertRaises(Exception):
            self.request(api.computer_change, change)
        self.computer(self.HEAD)
        self.turned_away('not_allowed', computer_changes.require_admin_computer, True, True, True)


class TheLastLook(Computer):
    """After the save and its log row, `confirm` reads what is stored: exactly what the phone showed, or nothing."""

    def test_a_page_that_stores_something_else(self):
        change = self.start()['change']
        self.phone()

        def save(page, **_):
            page.site.values.update({KEY: 0})
        with mock.patch.object(Page, 'save', save):
            self.confirm_refused('not_saved', change)
        self.assertEqual((self.row(change).state, self.tables[LOG]), ('Waiting', {}))
        self.assertEqual(self.confirm(change)['code'], 'done')

    def test_a_log_row_that_undid_the_save(self):
        """A deadlock at the Activity Log row undoes everything before it; the row's failure alone stops nothing."""
        change = self.start()['change']
        self.phone()
        self.keep()
        with mock.patch.object(admin_phone, 'record', side_effect=lambda *a: self.put_back()):
            body = self.body(change)
            self.sign(body, RID(1))
            self.turned_away('not_saved', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.row(change).state), ('3', 'Waiting'))

    def test_a_lock_error_while_the_row_is_closed(self):
        change = self.start()['change']
        self.phone()
        with mock.patch.object(fake.db, 'set_value', side_effect=fake.QueryDeadlockError()):
            body = self.body(change)
            self.sign(body, RID(1))
            self.turned_away('in_progress', api.admin_setting_set, **body)
        self.assertEqual((self.values[KEY], self.row(change).state), ('3', 'Waiting'))

    def test_a_stop_that_was_undone_is_sent_again(self):
        change = self.start()['change']
        self.phone()
        self.keep()
        fake.local.headers = {'X-Request-ID': RID(5)}
        with mock.patch.object(computer_changes, '_tell', side_effect=lambda name: self.put_back()):
            self.turned_away('in_progress', api.computer_change_stop, change, request_id=RID(5))
        self.assertEqual(self.request(api.computer_change_stop, change, request_id=RID(5))['code'], 'done')
        self.assertEqual((self.row(change).closed_because, len(self.told)), ('not_me', 1))


class AnotherPerson(Computer):
    """T1: someone sends the admin the code of THEIR change."""

    def test_another_admins_phone_sees_and_changes_nothing(self):
        change = self.start()['change']
        self.phone(ADMIN2)
        text = self.turned_away('change_not_yours', api.computer_change, change)
        self.assertNotRegex(text, r'\d|' + ADMIN)
        self.confirm_refused('change_not_yours', change)
        self.phone(ADMIN2)
        self.turned_away('change_not_yours', api.computer_change_stop, change, request_id=RID(3))
        self.assertEqual(self.row(change).state, 'Waiting')

    def test_the_owner_is_no_exception(self):
        change = self.start()['change']
        self.owner = True
        self.phone(ADMIN2)
        self.confirm_refused('change_not_yours', change)

    def test_the_try_is_written_down(self):
        change = self.start()['change']
        self.phone(ADMIN2)
        self.turned_away('change_not_yours', api.computer_change, change)
        self.confirm_refused('change_not_yours', change)
        self.phone()
        self.confirm_refused('change_mismatch', change, value='6')
        self.assertEqual([], self.records, 'the request itself is undone')
        self.assertEqual([(t['user'], t['what']) for t in self.tried],
                         [(ADMIN2, 'change_not_yours'), (ADMIN, 'change_mismatch')], 'once per person and change')
        self.confirm_refused('change_mismatch', change, value='6')
        self.assertEqual(len(self.tried), 2)
        fake.cache.data.clear()  # TRIED_EVERY_S later
        self.confirm_refused('change_mismatch', change, value='6')
        self.assertEqual(len(self.tried), 3)
        computer_changes.record_tried(**self.tried[0])  # the background job
        log, = self.records
        self.assertEqual((log['user'], log['subject']), (ADMIN2, 'computer-change: change_not_yours'))
        self.assertIn(ADMIN, log['content'])

    def test_a_change_of_a_person_who_is_no_admin_any_more(self):
        change = self.start()['change']
        self.users[ADMIN].roles = []
        self.phone()
        self.confirm_refused('not_allowed', change)


class WhatIsSigned(Computer):
    """T4 and T5: what was shown is what is signed is what is saved."""

    def test_any_other_value_than_the_one_started_is_refused(self):
        change = self.start()['change']
        self.phone()
        for number, other in enumerate((dict(value='6'), dict(key='computer_change_minutes'), dict(before='4'),
                                        dict(before=None), dict(reason='another reason'), dict(page='face'))):
            self.confirm_refused('change_mismatch', change, RID(10 + number), **other)
        self.assertEqual(self.row(change).state, 'Waiting')

    def test_a_body_changed_after_the_signature(self):
        change = self.start()['change']
        self.phone()
        self.sign(self.body(change, value='4'), RID(1))
        fake.local.request.get_data = lambda: json.dumps(self.body(change)).encode()
        self.turned_away('signature_mismatch', api.admin_setting_set, **self.body(change))
        self.assertEqual(self.saves, 0)

    def test_no_signature_a_wrong_key_and_signatures_switched_off(self):
        change = self.start()['change']
        self.phone()
        self.confirm_refused('signature_invalid', change, signer=KEYS[ADMIN2])
        fake.local.headers = {'X-Request-ID': RID(1)}
        self.turned_away('signature_needed', api.admin_setting_set, **self.body(change))
        self.phone()
        with mock.patch.dict(gates.SETTINGS, {'decision_signature': 'no'}):
            self.confirm_refused('signature_needed', change)
            self.back_to(ADMIN)  # and no new code is shown that nobody could confirm; reading stays open
            self.turned_away('signature_needed', api.computer_change_start, PAGE, KEY, '6', REASON)
            self.assertTrue(self.request(api.computer_list, 'settings')['pages'])
        self.assertEqual(self.row(change).state, 'Waiting')

    def test_no_check_in_no_change(self):
        change = self.start()['change']
        self.phone()
        with mock.patch.object(presence, 'checked_in', return_value=False):
            self.confirm_refused('no_check_in', change)

    def test_a_web_page_on_the_phone_is_not_the_app(self):
        change = self.start()['change']
        self.computer(ADMIN, 'phone', sid='phone-browser')
        self.turned_away('phone_only', api.computer_change, change)
        with mock.patch.dict(gates.SETTINGS, {'decision_web_view_unsigned': 'yes'}):
            self.turned_away('phone_only', api.admin_setting_set, **self.body(change))
        self.assertEqual(self.saves, 0)

    def test_the_settings_page_still_decides(self):
        """The page's own check runs again at the save, whatever was stored."""
        change = self.start()['change']
        self.row(change).new_value = '99'
        self.phone()
        self.confirm_refused('setting_invalid', change, value='99')

    def test_a_setting_that_became_the_owners_meanwhile(self):
        change = self.start()['change']
        self.phone()
        real = admin_phone.known_setting
        with mock.patch.object(admin_phone, 'known_setting', side_effect=lambda p, k: (*real(p, k)[:4], True)):
            self.owner = True
            self.assertEqual(NOT_HERE, self.confirm_refused('owner_only', change))


class OnlyOnce(Computer):
    """T3 and T9: a replay, a lost answer, two at once."""

    def test_a_lost_answer_sent_again_gets_the_first_answer(self):
        change = self.start()['change']
        self.phone()
        first = self.confirm(change)
        self.values[KEY] = '8'  # changed again since: the repeat must not touch it
        again = self.confirm(change)
        self.assertEqual({k: again[k] for k in first}, first)
        self.assertEqual((self.values[KEY], self.saves), ('8', 1))

    def test_the_same_change_under_a_new_request(self):
        change = self.start()['change']
        self.phone()
        self.confirm(change)
        self.values[KEY] = '3'
        body = self.body(change)
        self.sign(body, RID(2))
        self.turned_away('change_gone', api.admin_setting_set, **body)
        self.turned_away('change_gone', api.computer_change, change)
        self.assertEqual((self.values[KEY], self.saves), ('3', 1))

    def test_one_request_id_with_another_change(self):
        first = self.start()['change']
        self.phone()
        self.confirm(first)
        self.values[KEY] = '3'
        self.back_to(ADMIN)
        second = self.start()['change']
        self.phone()
        body = self.body(second)
        self.sign(body, RID(1))
        self.turned_away('request_id_mismatch', api.admin_setting_set, **body)
        self.assertEqual(self.saves, 1)

    def test_two_confirmations_at_the_same_moment(self):
        """The second waits at the row; the database then gives it the row as the first left it, or breaks the wait."""
        change = self.start()['change']
        self.phone()
        waited = computer_changes._locked

        def after_the_first(filters):
            row = self.row(change)
            if row.state == 'Waiting':  # the other request ends first
                row.update(state='Done', closed_because='saved', open_key=None)
            return waited(filters)
        with mock.patch.object(computer_changes, '_locked', side_effect=after_the_first):
            self.confirm_refused('change_gone', change)
        for error in (fake.QueryDeadlockError(), fake.QueryTimeoutError()):
            self.busy = error
            self.confirm_refused('in_progress', change)
        self.busy = None
        self.assertEqual(self.tables[LOG], {}, 'a refused request keeps nothing, so it can be sent again')
        self.assertEqual(self.confirm(change)['code'], 'done')
        self.assertEqual(self.saves, 1)

    def test_the_row_is_read_with_a_lock_before_anything_is_compared(self):
        change = self.start()['change']
        self.phone()
        asked, real = [], self.get_value

        def seen(doctype, filters, field=None, **more):
            if doctype == CHANGE:
                asked.append(bool(more.get('for_update')))
            return real(doctype, filters, field, **more)
        with mock.patch.object(fake.db, 'get_value', side_effect=seen):
            self.confirm(change)
        self.assertEqual(asked, [True])


class InTime(Computer):
    """T7, T9, T14 and "changed meanwhile"."""

    def test_the_last_second_and_the_first_too_late(self):
        change = self.start()['change']
        self.later(minutes=4, seconds=59)
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'waiting')
        self.phone()
        self.assertEqual(self.request(api.computer_change, change)['expires_in_s'], 1)
        self.later(seconds=1)
        self.turned_away('change_gone', api.computer_change, change)
        self.confirm_refused('change_gone', change)
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'expired')
        gates.NOW[0] -= datetime.timedelta(seconds=1)
        self.phone()
        self.assertEqual(self.confirm(change)['code'], 'done')

    def zone(self, hours):
        """Another time zone in System Settings: the site's clock jumps, the real time does not."""
        gates.NOW[0] += datetime.timedelta(hours=hours)
        self.ahead += datetime.timedelta(hours=hours)
        self.addCleanup(gates.NOW.__setitem__, 0, datetime.datetime(2026, 12, 2, 11, 0))

    def test_a_new_time_zone_moves_no_end(self):
        for hours in (-1, 1):       # the guard of an approval wants the day's check-in, so the clock stays within the day
            with self.subTest(hours=hours):
                self.doCleanups(), self.setUp()
                change = self.start()['change']
                self.zone(hours)
                self.later(minutes=4)
                self.assertEqual(self.request(api.computer_change_status, change)['expires_in_s'], 60)
                self.phone()
                self.assertEqual(self.request(api.computer_change, change)['expires_in_s'], 60)
                self.later(minutes=1)
                self.turned_away('change_gone', api.computer_change, change)
                self.confirm_refused('change_gone', change)
                self.back_to(ADMIN)
                self.assertEqual(self.request(api.computer_change_status, change)['state'], 'expired')

    def test_one_from_before_the_update_has_ended(self):
        change = self.start()['change']
        self.row(change)['ends_utc'] = None
        self.assertEqual(self.request(api.computer_change_status, change)['state'], 'expired')
        self.phone()
        self.confirm_refused('change_gone', change)
        self.back_to(ADMIN)
        self.assertEqual(self.start()['state'], 'waiting', 'a new one starts at once')

    def test_between_the_deploy_and_the_migrate_nothing_can_be_confirmed(self):
        self.migrated = False
        asked, value = [], fake.db.get_value

        def get_value(doctype, filters, fields='name', **more):
            if doctype == CHANGE:
                asked.extend(fields)
                row = value(doctype, filters, fields, **more)
                return row and gates.Bag({key: row.get(key) for key in fields})     # the table has no other column
            return value(doctype, filters, fields, **more)
        with mock.patch.object(fake.db, 'get_value', get_value):
            started = self.start()
            self.assertEqual((started['state'], started['expires_in_s']), ('expired', 0))
            self.phone()
            self.confirm_refused('change_gone', started['change'])
        self.assertNotIn('ends_utc', asked)
        self.assertIn('expires_at', asked)

    def test_the_owners_minutes_count(self):
        for minutes in (2, 10):
            gates.SETTINGS['computer_change_minutes'] = minutes
            self.back_to(ADMIN)
            started = self.start()
            self.assertEqual(started['expires_in_s'], minutes * 60)
            self.assertEqual(self.row(started['change']).expires_at, gates.NOW[0] + datetime.timedelta(minutes=minutes))

    def test_the_value_changed_meanwhile(self):
        change = self.start()['change']
        self.values[KEY] = '4'
        self.phone()
        said = self.turned_away('stale_decision', api.computer_change, change)
        body = self.body(change)
        self.sign(body, RID(1))
        self.assertEqual(self.turned_away('stale_decision', api.admin_setting_set, **body), said)
        app = gates.ROOT / 'mobile-native/core/src/main/kotlin/com/example/erp/core/AdminPhone.kt'
        self.assertIn(f'"stale_decision", "changed" -> "{said}"', app.read_text(encoding='utf-8'), 'one sentence, not two')
        self.assertEqual((self.values[KEY], self.saves, self.row(change).state), ('4', 0, 'Waiting'))

    def test_the_computer_was_signed_out(self):
        change = self.start()['change']
        session = sso.digest(f'c-{ADMIN}')
        self.phone()
        self.request(api.computer_change, change)
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=1 WHERE id=(SELECT browser FROM sessions WHERE hash=?)', (session,))
        self.turned_away('computer_signed_out', api.computer_change, change)
        self.confirm_refused('computer_signed_out', change)
        with sso.registry() as db:
            db.execute('UPDATE browsers SET revoked=0')
            db.execute('INSERT INTO revoked_oidc VALUES (?, 0)', (f'oidc-c-{ADMIN}',))
        self.confirm_refused('computer_signed_out', change)
        with sso.registry() as db:
            db.execute('DELETE FROM revoked_oidc')
            db.execute('DELETE FROM sessions WHERE hash=?', (session,))
        self.confirm_refused('computer_signed_out', change)


class GuessedIds(Computer):
    """T11 and T15."""

    def test_unknown_used_and_late_look_the_same(self):
        change = self.start()['change']
        self.phone()
        answers = {self.turned_away('change_gone', api.computer_change, 'x' * 22),
                   self.turned_away('change_gone', api.computer_change, ''),
                   self.turned_away('change_gone', api.computer_change, {'like': '%'})}
        self.later(minutes=6)
        answers.add(self.turned_away('change_gone', api.computer_change, change))
        self.assertEqual(len(answers), 1)

    def test_the_calls_are_limited_a_person(self):
        asked = []

        def rate_limit(**options):
            asked.append(options)

            def decorate(fn):
                def refused(*args, **kwargs):
                    raise fake.RateLimitExceededError()
                return refused
            return decorate
        with mock.patch.object(sys.modules['frappe.rate_limiter'], 'rate_limit', rate_limit):
            self.turned_away('limit_reached', api.computer_change_start, PAGE, KEY, '5', REASON)
            self.turned_away('limit_reached', api.computer_change, 'x')
            self.turned_away('limit_reached', api.computer_change_stop, 'x')
        self.assertEqual([(o['limit'], o['seconds'], o['methods'], o['ip_based'], o['user_based']) for o in asked],
                         [(60, 3600, ['POST'], False, True), (120, 3600, ['GET'], False, True),
                          (120, 3600, ['POST'], False, True)])


class NotMe(Computer):
    def stop(self, change, request_id=RID(5)):
        fake.local.headers = {'X-Request-ID': request_id}
        return self.request(api.computer_change_stop, change, request_id=request_id)

    def test_it_is_stopped_and_the_owner_and_the_admins_are_told(self):
        change = self.start()['change']
        self.phone()
        self.assertEqual(self.stop(change)['code'], 'done')
        self.assertEqual((self.row(change).state, self.row(change).closed_because), ('Cancelled', 'not_me'))
        self.confirm_refused('change_gone', change)
        self.assertEqual((len(self.told), len(self.alerts)), (1, 1))
        self.assertEqual(self.alerts[0][1], {'severity': 'critical'})
        for text in (*self.told[0], *self.alerts[0][0]):  # no name, no setting, no value
            for private in (ADMIN, ADMIN.upper(), KEY, PAGE, REASON):
                self.assertNotIn(private, text)
        self.assertEqual([r['subject'] for r in self.records if r['doctype'] == 'Activity Log'],
                         ['computer-change: stopped with "Not me"'])
        self.back_to(ADMIN)
        self.assertEqual(self.request(api.computer_change_status, change)['because'], 'not_me')

    def test_sent_again_it_is_told_once(self):
        change = self.start()['change']
        self.phone()
        self.stop(change)
        self.stop(change)
        self.stop(change, RID(6))
        self.assertEqual((len(self.told), len(self.alerts)), (1, 1))

    def test_after_the_time_it_is_still_told(self):
        change = self.start()['change']
        self.later(minutes=30)
        self.phone()
        self.stop(change)
        self.assertEqual((self.row(change).closed_because, len(self.told)), ('not_me', 1))

    def test_a_saved_change_cannot_be_stopped_any_more(self):
        change = self.start()['change']
        self.phone()
        self.confirm(change)
        with self.assertRaises(fake.ValidationError):
            self.stop(change, RID(7))
        self.assertEqual((fake.local.response['code'], self.told), ('change_gone', []))

    def test_it_is_stopped_even_when_nobody_can_be_told(self):
        change = self.start()['change']
        self.phone()
        with mock.patch.object(app_settings, 'tell_owners', side_effect=OSError('mail')):
            self.stop(change)
        self.assertEqual(self.row(change).closed_because, 'not_me')
        self.assertIn('No owner could be told', self.alerts[0][0][2])


PAGES = {  # DocType: (module under the app, class)
    'Phone App Settings': ('custom_hr.doctype.phone_app_settings.phone_app_settings', 'PhoneAppSettings'),
    'Field Face Settings': ('custom_hr.doctype.field_face_settings.field_face_settings', 'FieldFaceSettings'),
    'Phone Sign-up Settings': ('phone_app.doctype.phone_sign_up_settings.phone_sign_up_settings', 'PhoneSignupSettings'),
    'Field Approval Settings': ('custom_hr.doctype.field_approval_settings.field_approval_settings', 'FieldApprovalSettings'),
    'Field Attendance Exception Settings': (
        'custom_hr.doctype.field_attendance_exception_settings.field_attendance_exception_settings',
        'FieldAttendanceExceptionSettings'),
    'App Crash Settings': ('phone_app.doctype.app_crash_settings.app_crash_settings', 'AppCrashSettings'),
    'Notification Service Settings': (
        'notifications.doctype.notification_service_settings.notification_service_settings', 'NotificationServiceSettings'),
}
APP = 'erpnext_drive_integrations'
VERSION = app_settings.VERSION_DOCTYPE
ODD = ('', None, '  ', '1e2', '1_2_0', '7:5:', '07:05:00 tonight', '07:05 ', 'abc', '0', 0, True,
       '9' * 400, 10 ** 400, '1e400', 1e400)  # too large for a float, or read as endless


def cint(value):
    """Frappe's: anything that is no number is 0."""
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def flt(value):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0


CONVERT = {'Check': lambda v: 1 if cint(v) else 0, 'Int': cint, 'Float': flt}


class SinglePage:
    """Frappe's Document for a settings page, as far as it decides what is stored: numbers are read as their type, and
    on a save an Int, Check or Float field stores 0 for an empty value. The values are kept as text (tabSingles)."""

    def __init__(self, site, doctype):
        self.site, self.doctype, self.flags = site, doctype, gates.Bag()
        path = (jobs.gates.ROOT / APP).joinpath(*PAGES[doctype][0].split('.')).with_suffix('.json')
        self.types = {f['fieldname']: f['fieldtype'] for f in json.loads(path.read_text(encoding='utf-8'))['fields']}
        self.values = dict(site.singles[doctype])
        for key, kind in self.types.items():
            if kind == 'Check' or (kind in CONVERT and self.values.get(key) is not None):
                self.values[key] = CONVERT[kind](self.values.get(key))

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value

    def save(self, **_):
        self.validate()
        stored = {k: CONVERT[t](self.values.get(k)) if t in CONVERT else self.values.get(k)
                  for k, t in self.types.items() if t in CONVERT or k in self.values}
        self.site.singles[self.doctype] = {k: None if v is None else str(v) for k, v in stored.items()}
        self.site.saves += 1
        if hasattr(self, 'on_update'):
            self.on_update()


class RealPages(Computer):
    """The seven real settings pages (their own `validate` and `on_update`) on that stand-in."""

    def setUp(self):
        self.singles, self.versions = {}, []
        super().setUp()
        model, document = types.ModuleType('frappe.model'), types.ModuleType('frappe.model.document')
        document.Document = SinglePage
        modules = {name: sys.modules.get(name) for name in ('frappe.model', 'frappe.model.document')}
        sys.modules.update({'frappe.model': model, 'frappe.model.document': document})
        self.classes = {}
        for doctype, (module, name) in PAGES.items():
            sys.modules.pop(f'{APP}.{module}', None)
            self.classes[doctype] = getattr(importlib.import_module(f'{APP}.{module}'), name)
        for name, module in modules.items():
            sys.modules.pop(name) if module is None else sys.modules.__setitem__(name, module)
        from erpnext_drive_integrations.portal import browser_block, same_person
        for module, name, says in ((browser_block, 'changed', None), (browser_block, 'why_not_on', None), (same_person, 'lowered', None)):   # own tests
            patch = mock.patch.object(module, name, return_value=says)
            patch.start()
            self.addCleanup(patch.stop)
        self.found = admin_phone.pages()
        for doctype, items, _owner_only in self.found.values():
            self.singles[doctype] = {k: admin_phone.as_text(list(d) if isinstance(d, tuple) else d) for k, _l, d, _r in items}
        self.values = self.singles['Phone App Settings']
        for patch in (mock.patch.object(fake, 'get_single', side_effect=lambda d: self.classes[d](self, d)),
                      mock.patch.object(fake.db, 'get_singles_dict',
                                        side_effect=lambda d, cast=False: dict(self.singles.get(d, {})))):
            patch.start()
            self.addCleanup(patch.stop)
        self.keep()

    def keep(self):
        super().keep()
        self.kept_pages = copy.deepcopy((self.singles, self.versions))

    def put_back(self):
        super().put_back()
        self.singles, self.versions = copy.deepcopy(self.kept_pages)

    def request(self, call, *args, **kwargs):
        app_settings.forget_newest()
        return super().request(call, *args, **kwargs)

    def get_doc(self, *args, **more):
        if isinstance(args[0], dict) and args[0]['doctype'] == VERSION:
            return types.SimpleNamespace(flags=types.SimpleNamespace(),
                                         insert=lambda **_: self.versions.append(gates.Bag(args[0])))
        return super().get_doc(*args, **more)

    def get_all(self, doctype, filters=None, fields=None, pluck=None, **more):
        if doctype == VERSION:
            return self.versions[-1:]
        if doctype == 'User' and pluck:
            return [name for name in filters['name'][1] if name in self.users]
        return super().get_all(doctype, filters, fields, pluck, **more)

    def run_sql(self, query, values=None, **more):
        if VERSION in query:
            return self.versions[-1:]
        if 'tabSingles' in query:
            stored = self.singles[values[0]]
            return [[stored[values[1]]]] if values[1] in stored else []
        return super().run_sql(query, values, **more)

    def same(self, doctype, key, shown):
        """The stored text and the shown one are the same value (a Float may be stored as 5.0 and shown as 5)."""
        stored = admin_phone.as_text(self.singles[doctype].get(key))
        kind = self.classes[doctype](self, doctype).types[key]
        return CONVERT[kind](stored) == flt(shown) and shown != '' if kind in CONVERT else stored == shown


class EveryPage(RealPages):
    def test_every_key_of_every_page_stores_what_its_check_leaves(self):
        """Whoever saves (the Desk, the phone alone, the computer's change): what `validate` leaves is what is stored, so
        what was shown is what is stored; an empty number is its default, never 0."""
        self.owner, taken = True, 0
        self.assertEqual(len(self.found), 7)
        for page, (doctype, items, _owner_only) in self.found.items():
            for key, _label, default, _range in items:
                for odd in ODD:
                    before = dict(self.singles[doctype])
                    doc = fake.get_single(doctype)
                    doc.set(key, odd)
                    with self.subTest(page=page, key=key, value=odd):
                        try:
                            doc.validate()
                        except (fake.ValidationError, fake.PermissionError):
                            continue  # refused with a sentence, nothing stored
                        shown = admin_phone.as_text(doc.get(key))
                        doc.save()
                        self.assertTrue(self.same(doctype, key, shown), (shown, self.singles[doctype].get(key)))
                        if odd in ('', None) and isinstance(default, (int, float)):
                            self.assertEqual(flt(shown), default, 'empty means the default')
                        taken += 1
                    self.singles[doctype] = before
        self.assertGreater(taken, 300)

    def test_a_number_too_large_or_not_readable_is_refused_with_a_sentence(self):
        for page, key in (('app', 'remind_hours'), ('face', 'capture_per_hour'), ('notifications', 'reminder_hours'),
                          ('notifications', 'mail_max_age_seconds')):
            for number in ('9' * 400, 10 ** 400, '1e400', 1e400):
                with self.subTest(page=page, key=key, number=str(number)[:6]):
                    self.assertTrue(self.turned_away('setting_invalid', api.computer_change_start, page, key, number, REASON))
        self.owner = True  # a security number: the owner's phone gets the sentence too, not a server error
        self.phone()
        key = next(iter(self.found['signup'][2]))
        for number, bad in enumerate(('abc', '1e400', '-5')):
            body = dict(page='signup', key=key, value=bad, reason=REASON)
            self.sign(body, RID(70 + number))
            self.assertIn('a whole number from', self.turned_away('setting_invalid', api.admin_setting_set, **body))

    def test_a_security_setting_written_around_the_page_never_becomes_official_unseen(self):
        """The second security review: the owner confirms one shown setting, and the save would record another one, written
        straight into the database, as the owner's newest value."""
        self.owner = True
        for number, (page, key, held, good, bad) in enumerate((
                ('app', 'remind_hours', 'lock_misses', '4', '10'), ('app', 'remind_hours', 'lock_misses', '4', '999'),
                ('face', 'capture_per_hour', 'match_line', '0.55', '0.5'),
                ('face', 'capture_per_hour', 'match_line', '0.55', 'abc'))):
            with self.subTest(page=page, held=held, bad=bad):
                doctype = self.found[page][0]
                self.back_to(ADMIN)
                self.singles[doctype][held] = good
                app_settings.forget_newest()
                fake.get_single(doctype).save()  # the owner's own save on the page
                before, new = self.singles[doctype][key], str(100 + number) if page == 'face' else str(5 + number)
                started = self.start(new, key, page)
                self.singles[doctype][held] = bad  # around the page, after the change was started
                self.keep()
                kept = copy.deepcopy((self.singles, self.versions))
                label = next(item[1] for item in self.found[page][1] if item[0] == held)
                # the computer's way: at the confirmation, and already at the start of another one
                self.phone()
                body = self.body(started['change'], page=page, key=key, value=new, before=before)
                self.sign(body, RID(10 * number + 11))
                self.assertIn(label, self.turned_away('setting_invalid', api.admin_setting_set, **body))
                self.back_to(ADMIN)
                self.assertIn(label, self.turned_away('setting_invalid', api.computer_change_start, page, key, new, REASON))
                # the phone alone
                self.phone()
                alone = dict(page=page, key=key, value=new, reason=REASON, before=before)
                self.sign(alone, RID(10 * number + 12))
                self.assertIn(label, self.turned_away('setting_invalid', api.admin_setting_set, **alone))
                self.assertEqual((self.singles, self.versions), kept)
                # the setting itself is shown when it is changed, so the owner may put it right; then all goes on
                right = dict(page=page, key=held, value=good, reason=REASON, before=bad)
                self.sign(right, RID(10 * number + 13))
                self.request(api.admin_setting_set, **right)
                self.sign(body, RID(10 * number + 14))
                self.assertEqual(self.request(api.admin_setting_set, **body)['code'], 'done')
                self.assertEqual(json.loads(self.versions[-1].settings)[page][held], float(good))

    def test_the_settings_that_came_since_are_held_as_the_others(self):
        """P298, P336 and P349's settings. One the newest version does not know yet stops nobody; after the first save an
        owner's one written around the page is named and stops every other change; an admin's number never does."""
        self.owner = True
        doctype, key = self.found['app'][0], 'remind_hours'
        owners = {'own_face_hint': 'yes', 'speed_record': 'no', 'speed_record_people_off': f'{ADMIN}\n{ADMIN2}'}
        self.assertLessEqual(set(owners), set(self.found['app'][2]))
        self.assertNotIn('drawn_max_area_m2', self.found['app'][2])
        around = lambda: app_settings.written_around('app', fake.get_single(doctype).get)  # noqa: E731
        change = lambda value: admin_phone.change_setting('app', key, value, REASON)['value']  # noqa: E731
        self.phone()
        with mock.patch.object(presence, 'guard'):
            fake.get_single(doctype).save()
            version = json.loads(self.versions[-1].settings)
            for name in (*owners, 'drawn_max_area_m2'):  # a version from before these settings
                del version['app'][name]
            self.versions[-1]['settings'] = json.dumps(version)
            app_settings.forget_newest()
            self.singles[doctype].update(owners, drawn_max_area_m2='50000')
            self.assertEqual(around(), [])
            self.assertEqual(str(change('5')), '5')  # this save writes them into the newest version, the list too
            app_settings.forget_newest()
            self.assertEqual({n: json.loads(self.versions[-1].settings)['app'][n] for n in owners},
                             {**owners, 'speed_record_people_off': [ADMIN, ADMIN2]})
            self.assertEqual(around(), [])
            for name, bad in (('own_face_hint', 'no'), ('speed_record', 'yes'), ('speed_record', 'maybe'),
                              ('speed_record_people_off', ''), ('speed_record_people_off', ADMIN)):
                with self.subTest(name=name, bad=bad):
                    self.singles[doctype][name] = bad
                    self.assertEqual(around(), [name])
                    self.keep()  # as written straight into the database
                    label = app_settings.BY_KEY[name].label
                    self.assertIn(label, self.turned_away('setting_invalid', admin_phone.change_setting, 'app', key, '6', REASON))
                    self.singles[doctype][name] = owners[name]
            self.singles[doctype]['drawn_max_area_m2'] = '60000'
            self.assertEqual(around(), [])
            self.assertEqual(str(change('6')), '6')

    def test_a_time_with_more_text_is_refused(self):
        for value in ('7:5:', '07:05:00 tonight', '07:05 07:06', '07:05:00:00', '24:00', '7', '07:0x'):
            self.turned_away('setting_invalid', api.computer_change_start, 'notifications', 'day_start', value, REASON)
        self.assertEqual(self.start('07:05', 'day_start', 'notifications')['value'], '07:05:00')

    def test_a_switch_that_is_neither_on_nor_off_is_refused(self):
        from erpnext_drive_integrations.notifications import rules
        for bad in ('abc', '2', '1e0', '-1'):
            with self.subTest(value=bad), self.assertRaisesRegex(rules.RuleError, 'Mail notice: type 1 for on or 0 for off.'):
                rules.timing({'notice_mail': bad})
        self.assertEqual([rules.timing({'notice_mail': v}).notice_mail for v in (1, '1', True, 0, '0', False)],
                         [True] * 3 + [False] * 3)

    def test_the_whole_way_on_every_page_the_admin_may_change(self):
        for page, key, at_first, value, after in (
                ('face', 'capture_per_hour', '100', '', '120'), ('face', 'capture_per_hour', '100', None, '120'),
                ('face', 'capture_per_hour', '120', '1e2', '100'), ('face', 'capture_per_hour', '100', '1_2_0', '120'),
                ('notifications', 'reminder_hours', '6', '', '4'), ('notifications', 'mail_sound_every_seconds', '0', None, '60'),
                ('notifications', 'mail_max_age_seconds', '60', '1_2_0', '120'),
                ('notifications', 'day_start', '08:00:00', '', '07:00:00'), ('notifications', 'notice_mail', '0', '', '1'),
                ('signup', 'request_expiry_hours', '48', '', '72'), ('crash', 'retention_days', '60', None, '30'),
                ('app', 'remind_hours', '3', '', '2'), ('approvals', 'team_setup_approver', 'HR Head', '', 'Either')):
            with self.subTest(page=page, key=key, value=value):
                doctype = self.found[page][0]
                self.singles[doctype][key] = at_first
                self.back_to(ADMIN)
                change = self.start(value, key, page)['change']
                self.phone()
                shown = self.request(api.computer_change, change)
                self.assertEqual((shown['before'], shown['value']), (at_first, after))
                self.confirm(change, RID(self.number), page=page, key=key, value=shown['value'], before=shown['before'])
                self.assertEqual(self.singles[doctype][key], after)

    def test_emptying_an_admins_face_number_leaves_the_owners_numbers(self):
        """The security review's finding: 0 stored for an empty number made the page fall back to all defaults, and
        those were then recorded as the owner's newest values."""
        face = 'Field Face Settings'
        self.owner = True
        page = fake.get_single(face)
        page.set('match_line', 0.55)
        page.set('capture_per_hour', 100)
        page.save()
        self.owner = False
        app_settings.forget_newest()

        def owners():
            app_settings.forget_newest()
            newest = json.loads(self.versions[-1].settings)['face']
            live = app_settings.current()['face']
            keys = app_settings.version_values('face')
            self.assertGreater(len(keys), 5)
            return {k: (newest[k], live[k], flt(self.singles[face][k])) for k in keys}
        before = owners()
        self.assertEqual(before['match_line'], (0.55, 0.55, 0.55))
        self.keep()
        # the computer's way
        change = self.start('', 'capture_per_hour', 'face')['change']
        self.phone()
        self.confirm(change, page='face', key='capture_per_hour', value='120', before='100')
        self.assertEqual((owners(), self.singles[face]['capture_per_hour']), (before, '120'))
        # the phone alone
        self.singles[face]['capture_per_hour'] = '100'
        for number, empty in enumerate(('', None)):
            body = dict(page='face', key='capture_per_hour', value=empty, reason=REASON)
            self.sign(body, RID(50 + number))
            self.assertEqual(self.request(api.admin_setting_set, **body)['value'], 120)
            self.assertEqual((owners(), self.singles[face]['capture_per_hour']), (before, '120'))


class TheOldWay(Computer):
    """`admin_setting_set` without the computer's ID is as before, its kept fingerprints too."""

    def test_the_phone_changes_a_setting_by_itself(self):
        body = dict(page=PAGE, key=KEY, value='5', reason=REASON, before='3')
        self.phone()
        self.sign(body, RID(1))
        self.assertEqual(self.request(api.admin_setting_set, **body)['value'], 5)
        row, = self.tables[LOG].values()
        self.assertEqual(row.content_digest, request_log.fingerprint(body))
        log, = [r for r in self.records if r['doctype'] == 'Activity Log']
        self.assertEqual(log['content'], f'setting {PAGE}.{KEY}: 3 -> 5. {REASON}')


class Kept(Computer):
    def test_the_days_are_a_setting(self):
        setting = app_settings.BY_KEY['computer_change_keep_days']
        self.assertEqual((setting.default, setting.low, setting.high, setting.owner_only, setting.phone),
                         (30, 7, 90, False, False))
        self.start()
        self.later(days=8)
        computer_changes.purge()
        self.assertEqual(len(self.tables[CHANGE]), 1)
        with mock.patch.dict(gates.SETTINGS, {'computer_change_keep_days': 7}):
            computer_changes.purge()
        self.assertEqual(self.tables[CHANGE], {})

    def test_only_what_nobody_confirmed_goes_after_thirty_days(self):
        saved = self.start()['change']
        self.phone()
        self.confirm(saved)
        self.values[KEY] = '3'
        self.back_to(ADMIN)
        not_me = self.start()['change']
        self.row(not_me).update(state='Cancelled', closed_because='not_me', open_key=None)
        self.start('6'), self.start('7')
        self.later(days=29)
        computer_changes.purge()
        self.assertEqual(len(self.tables[CHANGE]), 4)
        self.later(days=2)
        computer_changes.purge()
        self.assertEqual({r.public_id for r in self.tables[CHANGE].values()}, {saved, not_me})


if __name__ == '__main__':
    unittest.main()
