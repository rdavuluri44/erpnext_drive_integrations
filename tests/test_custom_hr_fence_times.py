"""custom-hr: site fence entry and exit times as evidence for a missed check-in (P288; owner, 17 December 2026).

The rules without Frappe (fence_rules.py), then the calls of fence_times.py over a small fake Frappe: an event is kept
only from the key phone, for the person's own site, inside the shift and its margin, once per request ID, and with no
position; the daily job deletes what is older than the keep days; only HR and the person's approver read a day, and
only while it is under review; the claim is a draft Attendance Request for a day without an own check-in. Last, the
shape: the calls, the send-only token, the daily job, the doctype, the settings and the contract.
"""
import ast
import importlib.util
import json
import sys
import types
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HR = ROOT / 'erpnext_drive_integrations' / 'custom_hr'
sys.path.insert(0, str(ROOT))

NOW = datetime(2026, 12, 17, 12, 0, 0)


class Refused(Exception):
    pass


class Denied(Exception):
    pass


class Missing(Exception):
    pass


def _ok(have, op, value):
    if op == '=':
        return have == value
    if op == 'in':
        return have in value
    if have is None:
        return op == '!='
    return {'!=': have != value, '<': have < value, '<=': have <= value, '>=': have >= value}[op]


def _match(row, filters):
    if isinstance(filters, list):
        return all(_ok(row.get(field), op, value) for _doctype, field, op, value in filters)
    for key, want in (filters or {}).items():
        if isinstance(want, list):
            if not _ok(row.get(key), *want):
                return False
        elif row.get(key) != want:
            return False
    return True


class Row(dict):
    def __getattr__(self, key):
        return self.get(key)


def fake_frappe():
    frappe = types.ModuleType('frappe')
    frappe._ = lambda text: text
    frappe.whitelist = lambda **kw: (lambda function: function)
    frappe.local = types.SimpleNamespace(response={})
    frappe.session = types.SimpleNamespace(user='me@x')
    frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError = Denied, Refused, Missing
    frappe.tables = {}
    frappe.roles = {}
    frappe.get_roles = lambda user=None: list(frappe.roles.get(user, ()))

    def rows(doctype):
        return frappe.tables.setdefault(doctype, [])

    def find(doctype, which):
        if isinstance(which, str):
            which = {'name': which}
        return next((r for r in rows(doctype) if _match(r, which)), None)

    def get_value(doctype, which, fields='name', as_dict=False):
        row = find(doctype, which)
        if row is None:
            return None
        if isinstance(fields, list):
            return Row({f: row.get(f) for f in fields}) if as_dict else tuple(row.get(f) for f in fields)
        return row.get(fields)

    def get_all(doctype, filters=None, fields=None, pluck=None, order_by=None):
        found = [r for r in rows(doctype) if _match(r, filters)]
        if order_by:
            found.sort(key=lambda r: r.get(order_by.split()[0]))
        return [r.get(pluck) if pluck else Row({f: r.get(f) for f in fields}) for r in found]

    def delete(doctype, filters):
        frappe.tables[doctype] = [r for r in rows(doctype) if not _match(r, filters)]

    def set_value(doctype, name, values, update_modified=True):
        find(doctype, name).update(values)

    frappe.db = types.SimpleNamespace(get_value=get_value, exists=lambda d, w=None: (find(d, w) or {}).get('name'),
                                      delete=delete, set_value=set_value)
    frappe.UniqueValidationError = type('UniqueValidationError', (Exception,), {})

    def throw(message, exc=Refused):
        raise exc(message)

    frappe.throw = throw
    frappe.get_all = get_all
    frappe.counter = [0]

    class Doc(Row):
        def __setattr__(self, key, value):
            self[key] = value

        @property
        def flags(self):
            return self.setdefault('_flags', types.SimpleNamespace(field_service=False))

        def insert(self, ignore_permissions=False):
            if self['doctype'] == 'Field Fence Event' and not self.flags.field_service:
                raise Denied('only the fence service writes events')
            frappe.counter[0] += 1
            self['name'] = f'NEW-{frappe.counter[0]}'
            self['docstatus'] = 0
            self['ignored_permissions'] = ignore_permissions
            rows(self['doctype']).append(Row({k: v for k, v in self.items() if k != '_flags'}))

    frappe.get_doc = lambda values, name=None: Doc(values) if isinstance(values, dict) else Doc(find(values, name))
    utils = types.ModuleType('frappe.utils')
    utils.now_datetime = lambda: NOW
    utils.nowdate = lambda: str(NOW.date())
    utils.getdate = lambda value: date.fromisoformat(str(value)[:10])
    utils.get_datetime = lambda value: datetime.fromisoformat(str(value))
    utils.add_days = lambda moment, days: moment + timedelta(days=days)
    utils.get_system_timezone = lambda: None
    frappe.utils = utils
    sys.modules.update({'frappe': frappe, 'frappe.utils': utils})
    return frappe


frappe = fake_frappe()
from erpnext_drive_integrations.custom_hr import domain, fence_rules as rules, late_save  # noqa: E402
import erpnext_drive_integrations.custom_hr as package  # noqa: E402

SETTINGS = {'fence_times': 'yes', 'fence_shift_margin_minutes': 30, 'fence_keep_days': 45, 'late_save_max_days': 7}


class Fakes:
    """The modules fence_times reaches into, each as small as the calls need."""

    def __init__(self):
        self.answers, self.calls, self.from_phone, self.sites = {}, [], True, {'me@x': ['SITE-A']}
        self.request_log = types.SimpleNamespace(once=self.once, clean=lambda value: value, given=lambda value: value,
                                                 refuse=self.refuse, LOG='App Request')
        self.presence = types.SimpleNamespace(heartbeat_authentic=lambda: self.from_phone)
        self.access = types.SimpleNamespace(require_user=lambda: frappe.session.user,
                                            self_sites=lambda user=None: self.sites.get(user, []))
        # Day shift 09:00-18:00 and night shift 21:00-06:00.
        self.service = types.SimpleNamespace(_site_shift_times=lambda doc: [('Day', time(9), time(18)),
                                                                            ('Night', time(21), time(6))])
        self.app_settings = types.SimpleNamespace(value=lambda key: SETTINGS[key])

    def once(self, method, request_id, action, content=None, reference=None, reference_doctype=None, **more):
        """As request_log.once: the answer is kept as the App Request's `outcome` (JSON), and read back on a resend."""
        key = (method, request_id)
        if key in self.answers:
            return json.loads(self.answers[key]['outcome'])
        self.calls.append(method)
        answer = action()
        row = Row(name=f'REQ-{len(self.answers) + 1}', method=method, request_id=request_id, user=frappe.session.user,
                  outcome=json.dumps(answer, default=str), creation=NOW,
                  reference_doctype=reference_doctype, reference_name=reference(answer) if callable(reference) else reference)
        frappe.tables.setdefault('App Request', []).append(row)
        self.answers[key] = row
        return json.loads(row['outcome'])

    @staticmethod
    def refuse(message, code, exc=None):
        frappe.local.response['code'] = code
        raise (exc or Refused)(message)

    NAMES = ('request_log', 'presence', 'access', 'service', 'app_settings')

    def install(self):
        """Puts the fakes in place; returns what was there, for uninstall (other test files share the process)."""
        saved = {name: (sys.modules.get(f'erpnext_drive_integrations.custom_hr.{name}'), getattr(package, name, None)) for name in self.NAMES}
        for name in self.NAMES:
            sys.modules[f'erpnext_drive_integrations.custom_hr.{name}'] = getattr(self, name)
            setattr(package, name, getattr(self, name))
        return saved

    @staticmethod
    def uninstall(saved):
        for name, (module, attribute) in saved.items():
            key = f'erpnext_drive_integrations.custom_hr.{name}'
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module
            if attribute is None:
                if hasattr(package, name):
                    delattr(package, name)
            else:
                setattr(package, name, attribute)


class Base(unittest.TestCase):
    def setUp(self):
        frappe.tables.clear()
        frappe.roles.clear()
        frappe.local.response.clear()
        frappe.session.user = 'me@x'
        SETTINGS.update(fence_times='yes', fence_shift_margin_minutes=30, fence_keep_days=45)
        # This file's fake Frappe, also when another test file of the same run put its own in place.
        before = {key: sys.modules.get(key) for key in ('frappe', 'frappe.utils')}
        sys.modules.update({'frappe': frappe, 'frappe.utils': frappe.utils})
        self.addCleanup(lambda: [sys.modules.__setitem__(k, v) if v is not None else sys.modules.pop(k, None) for k, v in before.items()])
        self.fakes = Fakes()
        self.addCleanup(Fakes.uninstall, self.fakes.install())
        spec = importlib.util.spec_from_file_location('fence_times_under_test', HR / 'fence_times.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        frappe.tables['Employee'] = [Row(name='EMP-1', user_id='me@x', status='Active', company='Co',
                                         department='Site works', shift_request_approver=None),
                                     Row(name='EMP-2', user_id='worker@x', status='Active', company='Co'),
                                     Row(name='EMP-3', user_id='other@x', status='Active', company='Co')]
        frappe.tables['Field Worker Assignment'] = [Row(name='FWA-1', employee='EMP-2')]
        frappe.tables['Biometric Consent'] = [Row(name='BC-1', employee='EMP-1', status='Active', agreement_version='2026-12-6')]
        frappe.tables['Field Site'] = [Row(name='SITE-A', site_name='Site A'), Row(name='SITE-B', site_name='Site B')]
        frappe.tables['Department Approver'] = [Row(parent='Site works', parenttype='Department',
                                                    parentfield='shift_request_approver', approver='pm@x'),
                                                Row(parent='Site works', parenttype='Department',
                                                    parentfield='leave_approvers', approver='leaveboss@x')]

    def code(self, call):
        frappe.local.response.clear()
        try:
            call()
        except (Refused, Denied, Missing):
            return frappe.local.response.get('code')
        raise AssertionError('not refused')

    def event(self, at='2026-12-17T08:45:00', kind='entered', site='SITE-A', request_id='fence-0000000000000001',
              accuracy='18.4', offset=None, mock='0'):
        return self.m.record(site, kind, at, offset, accuracy, request_id, mock)

    def stored(self):
        """Every answer kept with a request ID (App Request `outcome`), as text."""
        return [r['outcome'] for r in frappe.tables.get('App Request', [])]

    def kept(self):
        return frappe.tables.get('Field Fence Event', [])


class Rules(unittest.TestCase):
    def code(self, call):
        try:
            call()
        except domain.RuleError as error:
            return error.code
        raise AssertionError('not refused')

    def test_only_entered_or_left(self):
        self.assertEqual((rules.kind_of('entered'), rules.kind_of(' left ')), ('Entered', 'Left'))
        for bad in ('inside', '', None, 1, 'Entered'):
            self.assertEqual(self.code(lambda: rules.kind_of(bad)), 'fence_invalid', bad)

    def test_an_unusable_accuracy_is_kept_empty_never_refused(self):
        self.assertEqual(rules.accuracy_of('18.44'), 18.4)
        self.assertEqual(rules.accuracy_of(0), 0.0)
        for bad in (None, '', 'near', -1, float('nan'), float('inf'), 10001, True):
            self.assertIsNone(rules.accuracy_of(bad), bad)

    def test_the_shift_window_with_its_margin(self):
        day, night = (time(9), time(18)), (time(21), time(6))
        on = lambda h, m=0, d=17: rules.in_shift_window(datetime(2026, 12, d, h, m), [day], 30)
        self.assertTrue(on(8, 30) and on(12) and on(18, 30))
        self.assertFalse(on(8, 29) or on(18, 31) or on(3))
        # A night shift: before midnight, after midnight (it began the day before), and its margins.
        nights = lambda h, m=0: rules.in_shift_window(datetime(2026, 12, 17, h, m), [night], 30)
        self.assertTrue(nights(20, 30) and nights(23) and nights(2) and nights(6, 30))
        self.assertFalse(nights(20, 29) or nights(6, 31) or nights(12))
        # No margin: the shift itself only; a negative margin counts as none.
        self.assertFalse(rules.in_shift_window(datetime(2026, 12, 17, 8, 59), [day], 0))
        self.assertFalse(rules.in_shift_window(datetime(2026, 12, 17, 8, 59), [day], -5))
        self.assertFalse(rules.in_shift_window(datetime(2026, 12, 17, 12), [], 30), 'a site without shifts records nothing')

    def test_the_reason(self):
        self.assertEqual(rules.reason_of('  phone was\n off  '), 'phone was off')
        self.assertEqual(self.code(lambda: rules.reason_of('abc')), 'reason_needed')
        self.assertEqual(self.code(lambda: rules.reason_of(None)), 'reason_needed')
        self.assertEqual(self.code(lambda: rules.reason_of('x' * 1001)), 'reason_too_long')
        self.assertEqual(self.code(lambda: rules.reason_of(12345)), 'fence_invalid')

    def test_the_agreement_version_and_mock(self):
        self.assertEqual([rules.agreement_number(v) for v in ('2026-12-6', '2026-12-12', '2026-12-5', 'synthetic', None,
                                                              '2026-11', '2026-11-draft-2', 'x2026-12-6', '2026-12-6b')],
                         [6, 12, 5, None, None, None, None, None, None])
        self.assertTrue(rules.agreement_covers('2026-12-6'))
        self.assertFalse(rules.agreement_covers('2026-12-5') or rules.agreement_covers(''))
        self.assertFalse(rules.mock_of('0') or rules.mock_of(None) or rules.mock_of(''))
        self.assertTrue(rules.mock_of('1') and rules.mock_of('yes') and rules.mock_of(1))

    def test_the_claimed_day(self):
        today = date(2026, 12, 17)
        self.assertEqual(rules.claim_day('2026-12-16', today, 45), date(2026, 12, 16))
        self.assertEqual(rules.claim_day('2026-11-02', today, 45), date(2026, 11, 2))
        self.assertEqual(self.code(lambda: rules.claim_day('2026-11-01', today, 45)), 'day_too_old')
        self.assertEqual(self.code(lambda: rules.claim_day('2026-12-18', today, 45)), 'day_invalid')
        for bad in ('16/12/2026', '', None, 20261216):
            self.assertEqual(self.code(lambda: rules.claim_day(bad, today, 45)), 'day_invalid', bad)


class Record(Base):
    def test_an_entry_in_the_shift_on_the_own_site_is_kept_with_no_position(self):
        answer = self.event(offset='60')
        self.assertEqual(set(answer), {'name'})
        [row] = self.kept()
        self.assertEqual(row['at'], datetime(2026, 12, 17, 8, 46), 'the phone time corrected by its clock difference')
        # The answer kept with the request ID (App Request, kept far longer than the events) carries no time.
        [outcome] = self.stored()
        self.assertEqual(set(json.loads(outcome)), {'name'})
        self.assertNotIn('08:4', outcome)
        self.assertEqual((row['user'], row['employee'], row['site'], row['kind'], row['accuracy_m'], row['received_at'],
                          row['request_id']), ('me@x', 'EMP-1', 'SITE-A', 'Entered', 18.4, NOW, 'fence-0000000000000001'))
        self.assertFalse({'latitude', 'longitude', 'location', 'route'} & set(row), 'no position is ever kept')

    def test_outside_the_shift_and_its_margin_nothing_is_kept(self):
        self.assertEqual(self.code(lambda: self.event(at='2026-12-17T08:29:00')), 'outside_shift')
        self.assertEqual(self.code(lambda: self.event(at='2026-12-16T19:30:00')), 'outside_shift')
        self.assertEqual(self.kept(), [])
        SETTINGS['fence_shift_margin_minutes'] = 90
        self.event(at='2026-12-16T19:30:00')
        self.assertEqual(len(self.kept()), 1, 'the admin\'s margin decides')

    def test_only_the_persons_own_sites(self):
        self.assertEqual(self.code(lambda: self.event(site='SITE-B')), 'not_your_site')
        self.assertEqual(self.code(lambda: self.event(site='')), 'fence_invalid')
        self.assertEqual(self.kept(), [])

    def test_only_the_key_phone_only_when_switched_on_only_self_check_in(self):
        self.fakes.from_phone = False
        self.assertEqual(self.code(self.event), 'phone_only')
        self.fakes.from_phone = True
        SETTINGS['fence_times'] = 'no'
        self.assertEqual(self.code(self.event), 'fence_times_off')
        SETTINGS['fence_times'] = 'yes'
        frappe.session.user = 'worker@x'  # a field worker: marked by the supervisor, no own fence times
        self.fakes.sites['worker@x'] = ['SITE-A']
        self.assertEqual(self.code(self.event), 'not_allowed')
        self.assertEqual(self.kept(), [])

    def test_a_made_up_location_and_an_older_agreement_are_refused(self):
        self.assertEqual(self.code(lambda: self.event(mock='1')), 'mock_location')
        frappe.tables['Biometric Consent'][0]['agreement_version'] = '2026-12-5'
        self.assertEqual(self.code(self.event), 'agreement_needed')
        frappe.tables['Biometric Consent'][0].update(agreement_version='2026-12-6', status='Ended')
        self.assertEqual(self.code(self.event), 'agreement_needed')
        self.assertEqual(self.kept(), [])

    def test_the_start_answer_says_whether_it_applies(self):
        self.assertTrue(self.m.applies('me@x'))
        self.assertFalse(self.m.applies('worker@x'), 'a field worker')
        self.assertFalse(self.m.applies('nobody@x'), 'no employee')
        frappe.tables['Biometric Consent'][0]['agreement_version'] = '2026-12-5'
        self.assertFalse(self.m.applies('me@x'), 'agreement version 5')
        frappe.tables['Biometric Consent'][0]['agreement_version'] = '2026-12-6'
        SETTINGS['fence_times'] = 'no'
        self.assertFalse(self.m.applies('me@x'), 'switched off')

    def test_bad_times_are_refused(self):
        self.assertEqual(self.code(lambda: self.event(at='')), 'fence_invalid')
        self.assertEqual(self.code(lambda: self.event(at='yesterday')), 'time_invalid')
        self.assertEqual(self.code(lambda: self.event(at='2026-12-17T12:05:00')), 'time_future')
        self.assertEqual(self.code(lambda: self.event(at='2026-12-01T09:30:00')), 'too_old_to_save')
        self.assertEqual(self.code(lambda: self.event(kind='inside')), 'fence_invalid')

    def test_a_resend_under_the_same_request_id_is_kept_once(self):
        first = self.event()
        again = self.event()
        self.assertEqual(first, again)
        self.assertEqual(len(self.kept()), 1)
        self.assertEqual(self.fakes.calls, ['fence_event'])
        self.event(kind='left', at='2026-12-17T11:40:00', request_id='fence-0000000000000002')
        self.assertEqual([r['kind'] for r in self.kept()], ['Entered', 'Left'])

    def test_the_doctype_takes_the_request_id_once_and_is_written_by_the_service_only(self):
        fields = {f['fieldname']: f for f in json.loads(
            (HR / 'doctype/field_fence_event/field_fence_event.json').read_text(encoding='utf-8'))['fields']}
        self.assertEqual(fields['request_id'].get('unique'), 1)
        self.assertTrue(all(f.get('read_only') for f in fields.values()))
        self.assertEqual(set(fields), {'user', 'employee', 'site', 'kind', 'at', 'accuracy_m', 'received_at', 'request_id'})
        with self.assertRaises(Denied):
            frappe.get_doc(dict(doctype='Field Fence Event', site='SITE-A')).insert(ignore_permissions=True)


class Keep(Base):
    def test_the_daily_job_deletes_only_what_is_older_than_the_keep_days(self):
        frappe.tables['Field Fence Event'] = [Row(name='old', at=NOW - timedelta(days=45, seconds=1)),
                                              Row(name='edge', at=NOW - timedelta(days=44, hours=23)),
                                              Row(name='new', at=NOW - timedelta(hours=1))]
        self.m.purge()
        self.assertEqual([r['name'] for r in self.kept()], ['edge', 'new'])
        SETTINGS['fence_keep_days'] = 1
        self.m.purge()
        self.assertEqual([r['name'] for r in self.kept()], ['new'])

    def test_the_daily_job_also_deletes_the_kept_answers_of_that_age(self):
        frappe.tables['App Request'] = [Row(name='old-event', method='fence_event', creation=NOW - timedelta(days=46)),
                                        Row(name='old-claim', method='fence_claim', creation=NOW - timedelta(days=46)),
                                        Row(name='new-event', method='fence_event', creation=NOW - timedelta(days=1)),
                                        Row(name='old-other', method='check_in', creation=NOW - timedelta(days=46))]
        self.m.purge()
        self.assertEqual([r['name'] for r in frappe.tables['App Request']], ['new-event', 'old-other'])

    def test_the_keep_days_have_a_cap(self):
        spec = importlib.util.spec_from_file_location('settings_now', HR / 'app_settings.py')
        settings = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(settings)
        keep, margin, switch = (settings.BY_KEY[k] for k in ('fence_keep_days', 'fence_shift_margin_minutes', 'fence_times'))
        self.assertEqual((keep.default, keep.low, keep.high, keep.owner_only), (45, 1, 90, False))
        self.assertEqual((margin.default, margin.low, margin.high), (30, 0, 180))
        self.assertEqual((switch.kind, switch.default, switch.owner_only, switch.phone), ('yes_no', 'no', True, True))
        with self.assertRaises(settings.SettingError):
            settings.check(keep, 91)


class Read(Base):
    def setUp(self):
        super().setUp()
        frappe.tables['Field Fence Event'] = [
            Row(employee='EMP-1', site='SITE-A', kind='Left', at=datetime(2026, 12, 16, 18, 40), accuracy_m=20.0,
                received_at=datetime(2026, 12, 16, 18, 41)),
            Row(employee='EMP-1', site='SITE-A', kind='Entered', at=datetime(2026, 12, 16, 7, 52), accuracy_m=None,
                received_at=datetime(2026, 12, 16, 7, 53)),
            Row(employee='EMP-1', site='SITE-A', kind='Entered', at=datetime(2026, 12, 15, 8, 0), accuracy_m=10.0,
                received_at=datetime(2026, 12, 15, 8, 0)),
            Row(employee='EMP-3', site='SITE-A', kind='Entered', at=datetime(2026, 12, 16, 9, 0), accuracy_m=10.0,
                received_at=datetime(2026, 12, 16, 9, 0))]
        frappe.tables['Attendance Request'] = [Row(name='AR-1', employee='EMP-1', docstatus=0,
                                                   from_date=date(2026, 12, 16), to_date=date(2026, 12, 16))]
        # AR-1 was made through the person's own fence_claim for 16 December.
        frappe.tables['App Request'] = [Row(name='REQ-1', method='fence_claim', user='me@x', outcome='{"name": "AR-1", "day": "2026-12-16"}',
                                            reference_doctype='Attendance Request', reference_name='AR-1')]

    def read(self, user, day='2026-12-16', employee='EMP-1'):
        frappe.session.user = user
        return self.m.day(employee, day)

    def test_hr_and_the_approver_on_record_read_a_day_under_review(self):
        frappe.roles['hr@x'] = {'HR User'}
        for user in ('hr@x', 'pm@x'):
            answer = self.read(user)
            self.assertEqual(answer['claim'], 'AR-1')
            self.assertEqual([(e['kind'], e['at']) for e in answer['events']],
                             [('Entered', '2026-12-16 07:52:00'), ('Left', '2026-12-16 18:40:00')], user)
            self.assertEqual(answer['events'][0]['site_label'], 'Site A')

    def test_nobody_else_and_not_the_person_themselves(self):
        frappe.roles['other@x'] = {'Employee', 'Projects Manager'}
        self.assertEqual(self.code(lambda: self.read('other@x')), 'not_allowed')
        self.assertEqual(self.code(lambda: self.read('leaveboss@x')), 'not_allowed', 'a leave approver is not the one')
        frappe.roles['me@x'] = {'HR User'}
        self.assertEqual(self.code(lambda: self.read('me@x')), 'not_allowed', 'never one\'s own review')

    def test_the_employees_own_approver_comes_before_the_departments(self):
        frappe.tables['Employee'][0]['shift_request_approver'] = 'own@x'
        self.assertEqual(self.read('own@x')['claim'], 'AR-1')
        self.assertEqual(self.code(lambda: self.read('pm@x')), 'not_allowed')

    def test_only_a_day_under_review(self):
        frappe.roles['hr@x'] = {'HR Manager'}
        self.assertEqual(self.code(lambda: self.read('hr@x', day='2026-12-15')), 'not_under_review')
        frappe.tables['Attendance Request'][0]['docstatus'] = 1  # decided: no longer under review
        self.assertEqual(self.code(lambda: self.read('hr@x')), 'not_under_review')
        self.assertEqual(self.code(lambda: self.read('hr@x', employee='EMP-404')), 'not_found')

    def test_a_claim_widened_afterwards_opens_no_other_day(self):
        frappe.roles['hr@x'] = {'HR Manager'}
        frappe.tables['Attendance Request'][0]['to_date'] = date(2026, 12, 17)  # HR widened the claimed draft
        self.assertEqual(self.code(lambda: self.read('hr@x', day='2026-12-17')), 'not_under_review')
        self.assertEqual(self.code(lambda: self.read('hr@x')), 'not_under_review', 'no longer the one-day claim')
        frappe.tables['Attendance Request'][0].update(from_date=date(2026, 12, 15), to_date=date(2026, 12, 15))
        self.assertEqual(self.code(lambda: self.read('hr@x', day='2026-12-15')), 'not_under_review', 'moved to another day')

    def test_a_draft_someone_else_made_opens_nothing(self):
        frappe.roles['hr@x'] = {'HR Manager'}
        frappe.tables['App Request'] = [Row(name='REQ-2', method='fence_claim', user='hr@x',
                                            reference_doctype='Attendance Request', reference_name='AR-1'),
                                        Row(name='REQ-3', method='hr_attendance_request', user='me@x',
                                            reference_doctype='Attendance Request', reference_name='AR-1')]
        self.assertEqual(self.code(lambda: self.read('hr@x')), 'not_under_review')


class Claim(Base):
    def claim(self, day='2026-12-16', reason='Phone battery was flat in the morning', request_id='claim-000000000001'):
        return self.m.claim(day, reason, request_id)

    def test_a_draft_attendance_request_with_the_days_own_times(self):
        frappe.tables['Field Fence Event'] = [Row(employee='EMP-1', site='SITE-A', kind='Entered',
                                                  at=datetime(2026, 12, 16, 7, 52), accuracy_m=12.0,
                                                  received_at=datetime(2026, 12, 16, 7, 52))]
        answer = self.claim()
        [request] = frappe.tables['Attendance Request']
        self.assertEqual((request['employee'], request['company'], request['from_date'], request['to_date'],
                          request['reason'], request['explanation'], request['docstatus']),
                         ('EMP-1', 'Co', date(2026, 12, 16), date(2026, 12, 16), 'On Duty',
                          'Phone battery was flat in the morning', 0))
        self.assertFalse(request['ignored_permissions'], 'made as the person, under Frappe HR\'s permissions')
        self.assertEqual(answer['name'], request['name'])
        self.assertEqual([e['at'] for e in answer['events']], ['2026-12-16 07:52:00'])
        self.assertNotIn('07:52', request['explanation'], 'no copy of the times outlives the keep days')
        [outcome] = self.stored()
        self.assertEqual(set(json.loads(outcome)), {'name', 'day'}, 'the kept answer carries no time')
        self.assertNotIn('07:52', outcome)
        self.assertEqual(self.claim(), answer, 'a resend gets the first answer, the times read again')
        self.assertEqual(len(frappe.tables['Attendance Request']), 1)

    def test_refused_for_a_day_with_an_own_check_in_or_a_request(self):
        frappe.tables['Field Attendance Entry'] = [Row(name='FAE-1', employee='EMP-1', attendance_date=date(2026, 12, 16),
                                                       entry_type='Self', state='Submitted')]
        self.assertEqual(self.code(self.claim), 'checked_in_that_day')
        frappe.tables['Field Attendance Entry'][0]['state'] = 'Rejected'
        frappe.tables['Attendance Request'] = [Row(name='AR-9', employee='EMP-1', docstatus=0,
                                                   from_date=date(2026, 12, 14), to_date=date(2026, 12, 18))]
        self.assertEqual(self.code(self.claim), 'duplicate')
        frappe.tables['Attendance Request'][0]['docstatus'] = 2  # cancelled: the day may be claimed again
        self.claim()
        self.assertEqual(len(frappe.tables['Attendance Request']), 2)

    def test_refused_when_off_for_field_workers_and_for_bad_input(self):
        self.assertEqual(self.code(lambda: self.claim(reason='abc')), 'reason_needed')
        self.assertEqual(self.code(lambda: self.claim(day='2026-12-18')), 'day_invalid')
        self.assertEqual(self.code(lambda: self.claim(day='2026-10-01')), 'day_too_old')
        frappe.tables['Biometric Consent'][0]['agreement_version'] = '2026-12-5'
        self.assertEqual(self.code(self.claim), 'agreement_needed')
        frappe.tables['Biometric Consent'][0]['agreement_version'] = '2026-12-6'
        frappe.session.user = 'worker@x'
        self.assertEqual(self.code(self.claim), 'not_allowed')
        SETTINGS['fence_times'] = 'no'
        self.assertEqual(self.code(self.claim), 'fence_times_off')
        self.assertNotIn('Attendance Request', {k for k, v in frappe.tables.items() if v})


class EndToEnd(Base):
    """fence_claim, then fence_day, through the real request_log.once: what App Request keeps is what opens the day."""

    def setUp(self):
        super().setUp()
        for name in ('handshake', 'request_log'):
            spec = importlib.util.spec_from_file_location(f'erpnext_drive_integrations.custom_hr.{name}', HR / f'{name}.py')
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            setattr(package, name, module)
            spec.loader.exec_module(module)
        frappe.tables['Field Fence Event'] = [Row(employee='EMP-1', site='SITE-A', kind='Entered',
                                                  at=datetime(2026, 12, 16, 7, 52), accuracy_m=12.0,
                                                  received_at=datetime(2026, 12, 16, 7, 53))]

    def test_the_claim_opens_exactly_its_day_and_keeps_no_time(self):
        answer = self.m.claim('2026-12-16', 'Phone battery was flat in the morning', 'claim-e2e-0000000001')
        [kept] = frappe.tables['App Request']
        self.assertEqual((kept['method'], kept['user'], kept['reference_doctype'], kept['reference_name']),
                         ('fence_claim', 'me@x', 'Attendance Request', answer['name']))
        self.assertEqual(json.loads(kept['outcome']), {'name': answer['name'], 'day': '2026-12-16'})
        self.assertEqual([e['at'] for e in answer['events']], ['2026-12-16 07:52:00'])
        again = self.m.claim('2026-12-16', 'Phone battery was flat in the morning', 'claim-e2e-0000000001')
        self.assertTrue(again.get('repeated'))
        self.assertEqual(again['events'], answer['events'], 'the times read again for a resend')
        frappe.session.user = 'pm@x'
        day = self.m.day('EMP-1', '2026-12-16')
        self.assertEqual((day['claim'], [e['at'] for e in day['events']]), (answer['name'], ['2026-12-16 07:52:00']))
        frappe.tables['Attendance Request'][0]['to_date'] = date(2026, 12, 17)
        self.assertEqual(self.code(lambda: self.m.day('EMP-1', '2026-12-17')), 'not_under_review')


class Shape(unittest.TestCase):
    def test_the_calls(self):
        source = (HR / 'api.py').read_text(encoding='utf-8')
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef fence_event(", source)
        self.assertIn("@frappe.whitelist(methods=['POST'])\ndef fence_claim(", source)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef fence_day(", source)
        times = (HR / 'fence_times.py').read_text(encoding='utf-8')
        self.assertIn("request_log.once('fence_event', request_id,", times)
        self.assertIn("request_log.once('fence_claim', request_id,", times)
        self.assertEqual(times.count('ignore_permissions=True'), 1, 'only the event itself is written past permissions')

    def test_only_the_event_goes_under_the_send_only_token(self):
        tree = ast.parse((HR / 'send_token.py').read_text(encoding='utf-8'))
        calls = next(n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'CALLS')
        names = [ast.unparse(k) for k in calls.keys]
        self.assertIn("_P + 'custom_hr.api.fence_event'", names)
        self.assertNotIn("_P + 'custom_hr.api.fence_claim'", names)
        self.assertNotIn("_P + 'custom_hr.api.fence_day'", names)

    def test_the_daily_job_and_the_desk(self):
        self.assertIn('"erpnext_drive_integrations.custom_hr.fence_times.purge"', (HR / 'hooks.py').read_text(encoding='utf-8'))
        doctype = json.loads((HR / 'doctype/field_fence_event/field_fence_event.json').read_text(encoding='utf-8'))
        self.assertEqual([p['role'] for p in doctype['permissions']], ['System Manager'])
        self.assertFalse(any(p.get(right) for p in doctype['permissions'] for right in ('write', 'create', 'delete')))

    def test_the_fingerprint_is_renewed(self):
        spec = importlib.util.spec_from_file_location('contract_now', HR / 'contract.py')
        contract = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(contract)
        self.assertEqual(contract.compute(), contract.FINGERPRINT)


if __name__ == '__main__':
    unittest.main()
