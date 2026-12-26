"""The archive for old files (P397): the real engine, ledger, stores, sealing, service and calls, on a small Frappe whose
database commits and rolls back, two folders and an S3 server on 127.0.0.1 as stores, and files of our own making.

These checks fail if an original goes before both copies were read back and compared; if a step that is cut off at any
point loses a file or never ends; if a full, missing, swapped or damaged store costs a file; if both stores may be one
place; if a changed or used file is taken away; if a damaged copy is handed over; if a copy can be read or changed
unseen where it lies; if a file's name or id becomes a path; if somebody learns of or asks for a file they may not open;
if a copy outlives its file; or if anything is on by default.
"""
import base64
import copy
import errno
import hashlib
import http.server
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
NOW = [datetime(2030, 1, 10, 23, 0)]


# ---------- a small Frappe whose database commits ----------

class Row(dict):
    __getattr__ = dict.get


class DB:
    def __init__(self):
        self.kept, self.now, self.singles = {}, {}, {}

    def commit(self):
        point('commit')
        self.kept = copy.deepcopy(self.now)

    def rollback(self, **_):
        self.now = copy.deepcopy(self.kept)

    def table(self, doctype):
        return self.now.setdefault(doctype, {})

    @staticmethod
    def fits(row, key, want):
        have = row.get(key)
        if not isinstance(want, (list, tuple)):
            return have == want
        op, value = want
        if op in ('in', 'not in'):
            return (have in value) == (op == 'in')
        if op == 'is':
            return (have in (None, '')) == (value == 'not set')
        if op == '!=':
            return have != value
        return have is not None and {'<': have < value, '<=': have <= value, '>': have > value}[op]

    def rows(self, doctype, filters=None, or_filters=None):
        if isinstance(filters, str):
            filters = {'name': filters}
        return [row for row in self.table(doctype).values()
                if all(self.fits(row, k, v) for k, v in (filters or {}).items())
                and (not or_filters or any(self.fits(row, k, (op, v)) for k, op, v in or_filters))]

    def get_value(self, doctype, filters, fields='name', as_dict=False, for_update=False):
        for row in self.rows(doctype, filters):
            return Row({f: row.get(f) for f in fields}) if as_dict else row.get(fields)
        return None

    def set_value(self, doctype, name, field, value=None):
        self.table(doctype)[name].update(field if isinstance(field, dict) else {field: value})

    def exists(self, doctype, filters):
        for row in self.rows(doctype, filters):
            return row['name']
        return None

    def get_singles_dict(self, doctype, cast=False, for_update=False):
        return dict(self.singles)

    def set_single_value(self, doctype, values):
        self.singles.update(values)

    def sql(self, query, params=()):
        if 'GET_LOCK' in query:
            free = not LOCKED
            return [[1 if free else 0]]
        return [[1]]


class Doc:
    def __init__(self, values):
        self.values, self.flags = values, types.SimpleNamespace()

    def insert(self, ignore_permissions=False):
        assert getattr(self.flags, 'file_archive_service', False)
        fields = SCHEMA[self.values['doctype']]
        assert set(self.values) - {'doctype'} <= set(fields), 'a field the record type does not have'
        name = self.values[fields['__name__']]
        assert name not in frappe.db.table(self.values['doctype'])
        frappe.db.table(self.values['doctype'])[name] = {
            **{f: None for f in fields}, **self.values, 'name': name, 'creation': NOW[0], 'modified': NOW[0]}
        return self


SCHEMA = {}
for folder in ('archived_file', 'archive_request', 'file_archive_settings'):
    data = json.loads((ROOT / 'erpnext_drive_integrations/file_archive/doctype' / folder / f'{folder}.json')
                      .read_text(encoding='utf-8'))
    SCHEMA[data['name']] = {f['fieldname']: f for f in data['fields'] if f['fieldtype'] not in
                            ('Section Break', 'Column Break')}
    if data.get('autoname'):
        SCHEMA[data['name']]['__name__'] = data['autoname'].split(':')[1]

frappe = types.ModuleType('frappe')
LOGGED, QUEUED, ALERTS, LOCKED = [], [], {}, []
frappe.db = DB()
frappe.conf = {}
frappe.session = types.SimpleNamespace(user='ravi@example.com')
frappe.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_patch=False)
frappe.whitelist = lambda *a, **k: (lambda fn: fn)
for name in ('ValidationError', 'PermissionError'):
    setattr(frappe, name, type(name, (Exception,), {}))


def throw(message, exc=None):
    raise (exc or frappe.ValidationError)(message)


def get_all(doctype, filters=None, fields=None, pluck=None, order_by='creation asc', limit_page_length=0, limit_start=0,
            or_filters=None):
    key, way = order_by.split()
    rows = sorted(frappe.db.rows(doctype, filters, or_filters), key=lambda r: (r.get(key) is not None, r.get(key) or 0),
                  reverse=way == 'desc')[limit_start:]
    rows = rows[:limit_page_length] if limit_page_length else rows
    return [row[pluck] for row in rows] if pluck else [Row({f: row.get(f) for f in fields or ['name']}) for row in rows]


frappe.throw, frappe.get_all, frappe.get_doc = throw, get_all, Doc
frappe.log_error = lambda message=None, title=None: LOGGED.append((title, message))
frappe.enqueue = lambda method, **k: QUEUED.append((method, k))
CACHE = {}
frappe.cache = types.SimpleNamespace(get_value=CACHE.get, set_value=lambda k, v, expires_in_sec=None: CACHE.update({k: v}))
SITE = [None]
frappe.get_site_path = lambda *parts: os.path.join(SITE[0], *parts)
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: NOW[0]
utils.get_datetime = lambda value: value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
utils.add_days = lambda value, days: value + timedelta(days=days)
model, document = types.ModuleType('frappe.model'), types.ModuleType('frappe.model.document')
document.Document = object
alerts = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
alerts.enabled = lambda: True
alerts.is_admin = lambda user=None: user == 'admin@example.com'
alerts.upsert = lambda source, alert: ALERTS.update({alert['key']: alert}) if alert['state'] == 'open' else \
    ALERTS.pop(alert['key'], None)
sys.modules.update({'frappe': frappe, 'frappe.utils': utils, 'frappe.model': model, 'frappe.model.document': document,
                    'erpnext_drive_integrations.admin_alerts.api': alerts})
import erpnext_drive_integrations.admin_alerts as alerts_package  # noqa: E402

alerts_package.api = alerts

from erpnext_drive_integrations.file_archive import api, engine, found, guards, kinds, ledger, rules, sealing, service, stores  # noqa: E402
from erpnext_drive_integrations.file_archive.kinds import links  # noqa: E402


# ---------- cutting a step off ----------

class Cut(BaseException):
    """The process is killed here."""


POINTS = {'at': None, 'count': 0, 'names': []}


def point(name):
    POINTS['count'] += 1
    POINTS['names'].append(name)
    if POINTS['at'] == POINTS['count']:
        raise Cut(name)


def cuts(target, *methods):
    """A cut may come just before and just after each of these steps."""
    for method in methods:
        real = getattr(target, method)

        def run(*args, _real=real, _name=method, **kwargs):
            point('before ' + _name)
            answer = _real(*args, **kwargs)
            point('after ' + _name)
            return answer
        setattr(target, method, run)
    return target


# ---------- the files of a kind, in memory ----------

class Files:
    """`file_links/old_files.py` as this module needs it (kinds/links.py, NEEDED), with the rules of the real one: what may
    leave and what may come back is what the file's own record names, and `old_files` goes by the record's mark."""
    says_sha256 = False         # the real `look` does not name it; the engine must be safe without

    def __init__(self):
        self.rows, self.bytes, self.busy, self.refuse = {}, {}, set(), set()

    def add(self, item, content, days=1200, name='Plan.pdf'):
        self.rows[item] = {'id': item, 'name': name, 'made_at': NOW[0] - timedelta(days=days), 'size': len(content),
                           'sha256': hashlib.sha256(content).hexdigest()}
        self.bytes[item] = content

    def edit(self, item, content):
        """A new version, for a kind whose files change: its record knows of it."""
        self.rows[item].update(size=len(content), sha256=hashlib.sha256(content).hexdigest())
        self.bytes[item] = content

    def right(self, item, sha256, size):
        if (self.rows[item]['sha256'], self.rows[item]['size']) != (sha256, size):
            raise kinds.Changed(item)

    def old_files(self, before, after, count):
        return [row for key, row in sorted(self.rows.items())
                if key > after and row['made_at'] < before and not frappe.db.table('mark').get(key, {}).get('away')][:count]

    def look(self, item):
        row = self.rows.get(item)
        return row and {'here': item in self.bytes, 'name': row['name'],
                        **({'sha256': row['sha256']} if self.says_sha256 else {})}

    def open_file(self, item):
        if item not in self.bytes:
            raise FileNotFoundError(item)
        return io.BytesIO(self.bytes[item])

    def leave_entry(self, item, sha256, size):
        if item in self.busy:
            raise kinds.Busy(item)
        self.right(item, sha256, size)
        if item in self.bytes and hashlib.sha256(self.bytes[item]).hexdigest() != sha256:
            raise kinds.Changed(item)
        self.mark(item, 1)
        self.bytes.pop(item, None)

    def put_back(self, item, source, sha256, size):
        self.right(item, sha256, size)
        content = b''.join(source)
        if hashlib.sha256(content).hexdigest() != sha256:
            raise kinds.Changed(item)
        self.bytes[item] = content
        self.mark(item, 0)

    @staticmethod
    def mark(item, away):
        """As `file_links` does it: the file's own record says so too, in the transaction the engine commits; the bytes
        know nothing of a transaction."""
        frappe.db.table('mark')[item] = {'name': item, 'away': away}

    def may_open(self, item, user):
        return item in self.rows and user not in self.refuse

    def link_for(self, item, user):
        return ''


def content(seed, size):
    return hashlib.sha256(str(seed).encode()).digest() * (size // 32 + 1)


KEY, OLD_KEY = base64.b64encode(b'k' * 32).decode(), base64.b64encode(b'o' * 32).decode()
SMALL_PIECE = 1000


def by_name(store):
    """A folder's disk, by its name."""
    if not os.path.isdir(store.path):
        raise stores.StoreMissing('folder')
    return {'a': 1, 'b': 2}.get(os.path.basename(store.path), 9)


class Case(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='file-archive-')
        self.addCleanup(shutil.rmtree, self.folder, True)
        SITE[0] = os.path.join(self.folder, 'site')
        for part in ('site', 'a', 'b'):
            os.mkdir(os.path.join(self.folder, part))
        NOW[0] = datetime(2030, 1, 10, 23, 0)
        POINTS.update(at=None, count=0, names=[])
        frappe.db = DB()
        frappe.session.user = 'ravi@example.com'
        for kept in (LOGGED, QUEUED, ALERTS, LOCKED, CACHE):
            kept.clear()
        self.files = Files()
        self.patch(links.Links, '_files', lambda _self: self.files)
        # The folders of a test are on one disk; the real check has its own test.
        self.patch(stores.FolderStore, 'device', by_name)
        self.patch(engine, 'ROOM_LEFT', 0)
        self.patch(sealing, 'PIECE', SMALL_PIECE)
        frappe.conf = {'file_archive': {'stores': [{'type': 'folder', 'path': self.path(n)} for n in 'ab'],
                                        'keys': [KEY]}}

    def patch(self, target, name, value):
        found = mock.patch.object(target, name, value)
        found.start()
        self.addCleanup(found.stop)

    def path(self, *parts):
        return os.path.join(self.folder, *parts)

    def start(self, on=True):
        found = service.setup()
        if on:
            frappe.db.singles['archive_links'] = '1'
        return found

    def entry(self, item):
        row = frappe.db.table(rules.ENTRY).get(ledger.entry_key('links', item))
        return Row(row) if row else None

    def copies(self, store):
        return sorted(p for p in Path(self.path(store)).rglob('*') if p.is_file() and p.name != stores.MARK)

    def bring(self, item='f1', user='ravi@example.com'):
        frappe.session.user = user
        answer = api.ask('links', item)
        frappe.db.commit()
        return answer


class Moving(Case):
    def test_nothing_is_on_and_nothing_moves_by_default(self):
        self.files.add('f1', b'text')
        self.start(on=False)
        self.assertEqual([service.settings()[s['key']] for s in rules.SWITCHES], [0, 0, 0])
        service.work()
        self.assertIn('f1', self.files.bytes)
        self.assertIsNone(self.entry('f1'))

    def test_without_a_profile_the_jobs_end_quietly_until_something_is_switched_on(self):
        frappe.conf = {}
        service.tick(), service.work()
        self.assertEqual((QUEUED, LOGGED, ALERTS), ([], [], {}))
        frappe.db.singles['archive_links'] = '1'
        service.tick(), service.work()
        self.assertEqual(len(QUEUED), 1)
        self.assertIn('file-archive-move', ALERTS)

    def test_old_files_move_and_young_ones_stay(self):
        for n, size in enumerate((0, 1, SMALL_PIECE - 1, SMALL_PIECE, SMALL_PIECE + 1, 5 * SMALL_PIECE)):
            self.files.add(f'f{n}', content(n, size)[:size])
        self.files.add('young', b'young', days=1094)
        self.start()
        report = service.work()
        self.assertEqual((report.moved, report.unmoved, report.finished), (6, [], True))
        self.assertEqual(list(self.files.bytes), ['young'])
        self.assertEqual((len(self.copies('a')), len(self.copies('b'))), (6, 6))
        self.assertEqual(self.entry('f1').state, rules.AWAY)
        self.assertEqual(ALERTS, {})
        self.assertEqual(os.listdir(os.path.join(SITE[0], 'private', 'file_archive')), [])

    def test_a_copy_holds_neither_the_text_nor_the_name(self):
        self.files.add('../../evil/id', b'SECRET WORDS ' * 50, name='../../../etc/passwd')
        self.start()
        self.assertEqual(service.work().moved, 1)
        for store in 'ab':
            [found] = self.copies(store)
            self.assertRegex(found.relative_to(self.path(store)).as_posix(), r'^copies/[0-9a-f]{2}/[0-9a-f]{32}$')
            self.assertNotIn(b'SECRET', found.read_bytes())
        self.assertFalse(os.path.exists(self.path('evil')))

    def test_a_name_that_is_not_ours_is_no_place(self):
        for name in ('../x', 'a' * 31, 'A' * 32, 'a' * 32 + '/..', '', 'a' * 31 + '\n'):
            with self.assertRaises(ValueError):
                stores.FolderStore(self.path('a')).put(name, io.BytesIO(b''), 0)

    def test_the_original_stays_when_a_copy_comes_back_different(self):
        self.files.add('f1', content(1, 3000))
        self.start()
        real = stores.FolderStore.get

        def bad(store, name):
            for block in real(store, name):
                yield block if name == stores.MARK or store.path.endswith('a') else block[:-1] + bytes([block[-1] ^ 1])
        with mock.patch.object(stores.FolderStore, 'get', bad):
            report = service.work()
        self.assertEqual((report.moved, report.unmoved[0][1]), (0, 'copy_wrong'))
        self.assertIn('f1', self.files.bytes)
        self.assertEqual(ALERTS['file-archive-move']['title'], service.ALERTS['move'])
        # Ten minutes later nothing is tried, and the alert stands; the next night it works and the alert closes.
        NOW[0] += timedelta(minutes=10)
        self.assertEqual(service.work().moved, 0)
        self.assertIn('file-archive-move', ALERTS)
        NOW[0] += timedelta(days=1)
        self.assertEqual(service.work().moved, 1)
        self.assertEqual(ALERTS, {})

    def test_a_full_store_and_an_unmounted_one_cost_nothing(self):
        self.files.add('f1', content(1, 3000))
        self.start()

        def full(handle):
            raise OSError(errno.ENOSPC, 'no space')
        with mock.patch.object(os, 'fsync', full):
            self.assertEqual(service.work().unmoved[0][1], 'store_full')
        self.assertEqual(self.copies('a') + self.copies('b'), [])
        # The share is gone and an empty folder of the server's own disk stands in its place.
        NOW[0] += timedelta(days=1)
        os.rename(self.path('b'), self.path('b-away'))
        os.mkdir(self.path('b'))
        report = service.work()
        self.assertEqual((report.moved, report.stores), (0, [(1, 'store_missing')]))
        self.assertEqual(os.listdir(self.path('b')), [])
        self.assertIn('f1', self.files.bytes)
        self.assertIn('file-archive-move', ALERTS)

    def test_no_room_for_the_copy_on_its_way(self):
        self.files.add('f1', content(1, 3000))
        self.start()
        with mock.patch.object(engine, 'ROOM_LEFT', 1 << 60):
            self.assertEqual(service.work().unmoved[0][1], 'no_room_here')
        self.assertIn('f1', self.files.bytes)

    def test_a_file_changed_or_used_meanwhile_stays(self):
        self.files.add('f1', content(1, 3000))
        self.files.add('f2', content(2, 3000))
        self.files.busy.add('f2')
        self.patch(links.Links, 'fixed', False)
        self.start()
        real = self.files.leave_entry

        def changed(item, sha256, size):
            if item == 'f1' and self.files.bytes['f1'] != b'new words':
                self.files.edit('f1', b'new words')
            real(item, sha256, size)
        self.files.leave_entry = changed
        report = service.work()
        self.assertEqual((report.moved, report.waiting, report.unmoved), (0, 2, []))
        self.assertEqual(self.files.bytes['f1'], b'new words')
        self.assertEqual(ALERTS, {})        # nothing is wrong: it waits for the next night
        self.assertEqual([self.entry(n).state for n in ('f1', 'f2')], [rules.COPYING] * 2)       # not "in the archive"
        # The next night the new words are copied, and the old copies are gone.
        NOW[0] += timedelta(days=1)
        self.files.busy.clear()
        self.assertEqual(service.work().moved, 2)
        self.assertEqual((len(self.copies('a')), len(self.copies('b'))), (2, 2))
        self.bring('f1')
        service.work()
        self.assertEqual(self.files.bytes['f1'], b'new words')

    def test_one_bad_file_does_not_hold_up_the_others(self):
        for n in range(3):
            self.files.add(f'f{n}', content(n, 100))
        real = self.files.open_file
        self.files.open_file = lambda item: (_ for _ in ()).throw(PermissionError('x')) if item == 'f1' else real(item)
        self.start()
        report = service.work()
        self.assertEqual((report.moved, [code for _, code in report.unmoved]), (2, ['failed_PermissionError']))

    def test_a_file_too_large_for_one_upload_stays(self):
        self.files.add('f1', b'x')
        self.files.rows['f1']['size'] = rules.MAX_FILE_BYTES + 1
        self.start()
        self.assertEqual(service.work().moved, 0)
        self.assertIsNone(self.entry('f1'))

    def test_a_night_has_its_limit_and_its_speed(self):
        for n in range(4):
            self.files.add(f'f{n}', content(n, 2000)[:2000])
        self.start()
        with mock.patch.object(service, 'GB', 200):      # 20 "GB" are 4000 bytes: two files
            report = service.work()
            self.assertEqual((report.moved, report.finished), (2, False))
            self.assertEqual(service.work().moved, 0)
            # What people asked for is not held back by it.
            self.bring('f0')
            self.assertEqual(service.work().returned, 1)
            NOW[0] += timedelta(days=1)
            self.assertEqual(service.work().moved, 2)
        waits, clock = [], [0.0]
        slow = engine.Engine(None, {}, [], [], None, '', {'speed': 1000}, None, pause=waits.append, tick=lambda: clock[0])
        self.assertEqual(b''.join(slow._slowly([b'x' * 2000, b'y' * 1000])), b'x' * 2000 + b'y' * 1000)
        self.assertEqual(waits, [2.0, 3.0])

    def test_a_step_begins_nothing_after_its_time(self):
        self.files.add('f1', b'one')
        self.start()
        with mock.patch.object(service, 'STEP_SECONDS', -1):
            report = service.work()
        self.assertEqual((report.moved, report.finished), (0, False))

    def test_only_one_step_at_a_time(self):
        self.start()
        LOCKED.append(1)
        self.assertIsNone(service.work())

    def test_a_kind_that_does_not_list_in_order_cannot_go_round_for_ever(self):
        self.start()
        self.files.add('f1', b'1'), self.files.add('f2', b'2')
        self.files.old_files = lambda before, after, count: list(self.files.rows.values())[::-1] * 25
        self.assertEqual(service.work().failed, [('links', 'failed_ValueError')])

    def test_an_error_in_one_kind_is_told_and_the_rest_gets_its_turn(self):
        for n in ('f1', 'f2'):
            self.files.add(n, content(n, 2500))
        self.start(), service.work()
        self.bring('f1'), service.work()
        NOW[0] += timedelta(days=181)       # f1's days are over, f2 is due for the regular check

        def broken(*_, **__):
            raise ConnectionError('x')
        real, self.files.old_files = self.files.old_files, broken
        report = service.work()
        self.assertEqual((report.failed, report.moved, report.checked), ([('links', 'failed_ConnectionError')], 1, 1))
        self.assertIn('file-archive-move', ALERTS)
        self.files.old_files = real
        service.work()
        self.assertEqual(ALERTS, {})
        with mock.patch.object(engine.Engine, 'step', broken):
            self.assertEqual(service.work().failed, [('step', 'failed_ConnectionError')])
        self.assertIn('file-archive-move', ALERTS)

    def test_a_file_that_is_damaged_before_its_first_move_is_told_and_stays(self):
        for says in (False, True):
            with self.subTest(record_says=says):
                self.setUp()
                self.files.says_sha256 = says
                self.files.add('f1', content(1, 2500))
                self.files.bytes['f1'] = b'X' + self.files.bytes['f1'][1:]
                self.start()
                report = service.work()
                self.assertEqual((report.moved, [code for _, code in report.damaged]), (0, ['damaged_here']))
                self.assertEqual((self.entry('f1').problem, self.entry('f1').state), ('damaged_here', rules.COPYING))
                self.assertEqual(ALERTS['file-archive-damaged']['title'], 'File archive: damaged_here')
                self.assertIn('f1', self.files.bytes)
                # Made whole by hand, from a backup: it goes, and the alert closes.
                self.files.bytes['f1'] = content(1, 2500)
                NOW[0] += timedelta(days=1)
                self.assertEqual(service.work().moved, 1)
                self.assertEqual(ALERTS, {})
                self.bring(), service.work()
                self.assertEqual(self.files.bytes['f1'], content(1, 2500))

    def test_a_store_that_changes_just_before_the_original_goes_stops_the_move(self):
        self.files.add('f1', content(1, 2500))
        self.start()
        real = engine.Engine._make_copies

        def unmounted(self_, entry, adapter):
            real(self_, entry, adapter)
            os.rename(self.path('b'), self.path('b-away')), os.mkdir(self.path('b'))
        with mock.patch.object(engine.Engine, '_make_copies', unmounted):
            self.assertEqual([code for _, code in service.work().unmoved], ['store_missing'])
        self.assertIn('f1', self.files.bytes)


class CutOff(Case):
    """Killed before or after each single step: nothing is ever lost, and the next step finishes the work."""
    TEXT = content('cut', 2500)

    def run_with_cuts(self, prepare, act, check, least):
        number = 1
        while True:
            for part in 'ab':
                shutil.rmtree(self.path(part)), os.mkdir(self.path(part))
            frappe.db, POINTS['at'] = DB(), None
            NOW[0] = datetime(2030, 1, 10, 23, 0)
            self.files.__init__()
            self.files.add('f1', self.TEXT)
            self.start()
            prepare()
            POINTS.update(at=number, count=0, names=[])
            with mock.patch.multiple(stores.FolderStore, put=cut_method(stores.FolderStore.put),
                                     delete=cut_method(stores.FolderStore.delete)), \
                    mock.patch.multiple(self.files, create=True, leave_entry=cut_method(self.files.leave_entry),
                                        put_back=cut_method(self.files.put_back)):
                try:
                    act()
                    done = True
                except Cut:
                    done = False
            where = POINTS['names'][-1] if POINTS['names'] else ''
            POINTS['at'] = None
            frappe.db.rollback()        # the killed connection's transaction
            with self.subTest(cut=number, where=where):
                self.assertTrue(self.safe(), 'the file is neither here nor in both stores')
                NOW[0] += timedelta(minutes=10)
                service.work()
                NOW[0] += timedelta(days=1)
                service.work()
                check()
            if done:
                break
            number += 1
        self.assertGreaterEqual(number, least)

    def safe(self):
        entry = self.entry('f1')
        if self.files.bytes.get('f1') == self.TEXT or (entry and entry.state in (rules.DELETING, rules.DELETED)):
            return True
        sealer = sealing.Sealer([KEY])
        return all(b''.join(sealer.open(entry.copy_name, stores.FolderStore(self.path(s)).get(entry.copy_name))) == self.TEXT
                   for s in 'ab')

    def test_on_the_way_out(self):
        def check():
            self.assertEqual((self.entry('f1').state, self.files.bytes), (rules.AWAY, {}))
            self.assertEqual(frappe.db.table('mark')['f1']['away'], 1)
            self.assertTrue(self.safe())
            self.assertEqual((len(self.copies('a')), len(self.copies('b'))), (1, 1))
        self.run_with_cuts(lambda: None, service.work, check, least=12)

    def test_a_new_version_on_its_way_out(self):
        self.patch(links.Links, 'fixed', False)

        def prepare():
            self.files.edit('f1', content('earlier', 2600))
            service.work()
            self.bring(), service.work()
            self.files.edit('f1', self.TEXT)
            NOW[0] += timedelta(days=31)

        def check():
            self.assertEqual((self.entry('f1').state, self.files.bytes, self.entry('f1').old_copy), (rules.AWAY, {}, ''))
            self.assertTrue(self.safe())
            self.assertEqual((len(self.copies('a')), len(self.copies('b'))), (1, 1))
        self.run_with_cuts(prepare, service.work, check, least=16)

    def test_on_the_way_back(self):
        def prepare():
            service.work()
            self.bring()

        def check():
            self.assertEqual((self.entry('f1').state, self.files.bytes.get('f1')), (rules.HERE, self.TEXT))
            self.assertEqual(frappe.db.table('mark')['f1']['away'], 0)
            [request] = frappe.db.table(rules.REQUEST).values()
            self.assertEqual(request['state'], rules.SERVED)
        self.run_with_cuts(prepare, service.work, check, least=6)

    def test_at_the_end(self):
        def prepare():
            service.work()
            del self.files.rows['f1']
            service.forget('links', 'f1')
            frappe.db.commit()

        def check():
            self.assertEqual((self.entry('f1').state, self.copies('a') + self.copies('b')), (rules.DELETED, []))
        self.run_with_cuts(prepare, service.work, check, least=6)

    def test_a_half_written_copy_is_no_copy(self):
        """Power off in the middle of a write: the half file has another name, and goes with the next try."""
        self.files.add('f1', self.TEXT)
        self.start()
        with mock.patch.object(os, 'replace', side_effect=Cut), mock.patch.object(os, 'unlink'):
            with self.assertRaises(Cut):
                service.work()
        frappe.db.rollback()
        self.assertEqual([p.suffix for p in self.copies('a')], ['.part'])
        self.assertEqual(service.work().moved, 1)
        self.assertEqual([p.suffix for p in self.copies('a')], [''])
        # The sealed copy on its way was left in the spool too, and is gone.
        self.assertEqual(os.listdir(os.path.join(SITE[0], 'private', 'file_archive')), [])


def cut_method(real):
    if hasattr(real, '__self__'):       # a bound method of one object
        def bound(*args, **kwargs):
            point('before ' + real.__name__)
            real(*args, **kwargs)
            point('after ' + real.__name__)
        return bound

    def method(self, name, *args):
        if name == stores.MARK:
            return real(self, name, *args)
        point('before ' + real.__name__)
        real(self, name, *args)
        point('after ' + real.__name__)
    return method


class Back(Case):
    TEXT = content('back', 2500)

    def setUp(self):
        super().setUp()
        self.files.add('f1', self.TEXT)
        self.start()
        service.work()
        self.assertEqual(self.files.bytes, {})

    def damage(self, store, how='bit'):
        [found] = self.copies(store)
        if how == 'gone':
            found.unlink()
            return
        text = bytearray(found.read_bytes())
        if how == 'cut':
            text = text[:-(SMALL_PIECE // 2 + 16)]
        else:
            text[len(text) // 2] ^= 1
        found.write_bytes(text)

    def test_a_file_that_broke_here_is_made_whole_from_the_copies_and_they_stay(self):
        """The review's critical finding: the damaged bytes counted as another version, and both good copies were deleted."""
        for says in (False, True):
            with self.subTest(record_says=says):
                self.setUp()
                self.files.says_sha256 = says
                self.bring(), service.work()
                before = {s: self.copies(s)[0].read_bytes() for s in 'ab'}
                self.files.bytes['f1'] = b'X' + self.TEXT[1:]
                NOW[0] += timedelta(days=31)
                report = service.work()
                self.assertEqual((report.moved, [code for _, code in report.damaged]), (0, ['damaged_here']))
                self.assertEqual({s: self.copies(s)[0].read_bytes() for s in 'ab'}, before)
                self.assertEqual(self.files.bytes['f1'], self.TEXT)
                self.assertIn('file-archive-damaged', ALERTS)
                NOW[0] += timedelta(days=1)
                self.assertEqual(service.work().moved, 1)
                self.assertEqual(ALERTS, {})
                # Broken again, and no copy is right either: nothing is deleted, nothing goes.
                self.bring(), service.work()
                self.files.bytes['f1'] = b'X' + self.TEXT[1:]
                self.damage('a'), self.damage('b')
                NOW[0] += timedelta(days=31)
                self.assertEqual((service.work().moved, len(self.copies('a')), len(self.copies('b'))), (0, 1, 1))
                self.assertIn('f1', self.files.bytes)

    def test_the_copies_of_an_earlier_version_go_when_the_new_one_is_safe(self):
        self.patch(links.Links, 'fixed', False)
        self.bring(), service.work()
        [old] = self.copies('a')
        self.files.edit('f1', b'new words')
        NOW[0] += timedelta(days=31)

        def full(store, name, source, size):
            raise stores.StoreFull('full')
        with mock.patch.object(stores.FolderStore, 'put', full):
            self.assertEqual([code for _, code in service.work().unmoved], ['store_full'])
        self.assertEqual((self.copies('a'), len(self.copies('b'))), ([old], 1))         # the last ones known to be right
        # The file is lost here before the new version was safe: the earlier one can still be had.
        kept = self.files.bytes.pop('f1')
        self.files.rows['f1'].update(size=len(self.TEXT), sha256=hashlib.sha256(self.TEXT).hexdigest())
        self.bring(), service.work()
        NOW[0] += timedelta(days=1)
        service.work()
        self.assertEqual(self.files.bytes['f1'], self.TEXT)
        self.files.edit('f1', kept)
        NOW[0] += timedelta(days=31)
        self.assertEqual(service.work().moved, 1)
        self.assertEqual((len(self.copies('a')), len(self.copies('b'))), (1, 1))
        self.assertNotIn(old, self.copies('a'))
        self.bring(), service.work()
        self.assertEqual(self.files.bytes['f1'], b'new words')

    def test_a_file_that_disappeared_here_is_not_given_up_while_a_store_gives_no_answer(self):
        real = stores.FolderStore.get

        def down(store, name):
            if name == stores.MARK:     # the store is there, and every copy ends in a server error
                return real(store, name)
            raise stores.StoreError('s3: InternalError')

        def one_down(store, name):
            return down(store, name) if store.path == self.path('b') else real(store, name)
        for case, code in (('down', 'store_missing'), ('key', 'key_missing'), ('one wrong, one down', 'store_missing'),
                           ('both wrong', 'original_missing')):
            with self.subTest(case):
                self.setUp()
                self.bring(), service.work()
                for note in api.news()['news']:
                    api.seen(note['id'])
                frappe.db.commit()
                del self.files.bytes['f1']
                good = {s: self.copies(s)[0].read_bytes() for s in 'ab'}
                if case != 'down' and case != 'key':
                    self.damage('a')
                if case == 'both wrong':
                    self.damage('b')
                self.bring()
                keys = frappe.conf['file_archive']['keys']
                if case == 'key':
                    frappe.conf['file_archive']['keys'] = [base64.b64encode(b'n' * 32).decode()]
                with mock.patch.object(stores.FolderStore, 'get', {'down': down, 'one wrong, one down': one_down}.get(case, real)):
                    self.assertEqual([c for _, c in service.work().undelivered], [code])
                events = [note['event'] for note in api.news()['news']]
                if case == 'both wrong':        # both answered, and neither copy is right: told at once
                    self.assertEqual(events, ['failed'])
                    continue
                self.assertEqual(events, [])
                # Tried again by itself, without a second ask.
                frappe.conf['file_archive']['keys'] = keys
                self.copies('a')[0].write_bytes(good['a'])
                NOW[0] += timedelta(hours=1, minutes=1)
                self.assertEqual(service.work().returned, 1)
                self.assertEqual(self.files.bytes['f1'], self.TEXT)

    def test_a_file_that_disappeared_here_can_be_asked_for_again(self):
        self.bring(), service.work()
        self.assertEqual(api.ask('links', 'f1')['state'], 'here')
        del self.files.bytes['f1']
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['state'], 'archived')
        self.assertEqual(self.bring()['state'], 'asked')
        self.assertEqual(service.work().returned, 1)
        self.assertEqual(self.files.bytes['f1'], self.TEXT)
        # Nobody asks: at the end of its days it is in the archive.
        del self.files.bytes['f1']
        NOW[0] += timedelta(days=31)
        report = service.work()
        self.assertEqual((len(report.gone), self.entry('f1').state), (1, rules.AWAY))
        self.assertEqual((frappe.db.table('mark')['f1']['away'], ALERTS), (1, {}))

    def test_newer_bytes_are_never_replaced_by_an_older_copy(self):
        """Cut off between "leaving" and the removal, and changed since then."""
        self.patch(links.Links, 'fixed', False)
        self.bring(), service.work()
        frappe.db.table(rules.ENTRY)[self.entry('f1').name]['state'] = rules.LEAVING
        self.files.edit('f1', b'newer')
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['state'], 'here')
        self.bring(user='priya@example.com')
        service.work()
        self.assertEqual((self.files.bytes['f1'], self.entry('f1').state), (b'newer', rules.HERE))

    def test_no_room_here_for_what_comes_back(self):
        self.bring()
        with mock.patch.object(engine, 'ROOM_LEFT', 1 << 60):
            self.assertEqual(service.work().undelivered[0][1], 'no_room_here')
        self.assertEqual((self.entry('f1').state, self.files.bytes), (rules.AWAY, {}))

    def test_a_deletion_that_does_not_get_through_is_told(self):
        service.forget('links', 'f1')
        frappe.db.commit()
        frappe.db.singles['archive_links'] = '0'        # also when every kind is off
        os.rename(self.path('b'), self.path('b-away'))
        report = service.work()
        self.assertEqual([code for _, code in report.undeleted], ['not_deleted'])
        self.assertEqual(ALERTS['file-archive-delete']['title'], 'File archive: not_deleted')
        os.rename(self.path('b-away'), self.path('b'))
        NOW[0] += timedelta(hours=2)
        self.assertEqual(service.work().deleted, 1)
        self.assertEqual(ALERTS, {})

    def test_copies_that_are_right_again_are_no_problem_any_more(self):
        good = {s: self.copies(s)[0].read_bytes() for s in 'ab'}
        self.damage('a'), self.damage('b')
        NOW[0] += timedelta(days=181)
        service.work()
        self.assertEqual(self.entry('f1').problem, 'both_copies_wrong')
        for s in 'ab':
            self.copies(s)[0].write_bytes(good[s])
        NOW[0] += timedelta(days=2)
        self.assertEqual(service.work().checked, 1)
        self.assertEqual((self.entry('f1').problem, ALERTS), ('', {}))

    def test_after_the_database_was_put_back_the_copies_are_found_and_adopted(self):
        self.files.add('f2', content('two', 2500))
        self.files.add('f3', content('three', 2600))
        service.work()
        for doctype in (rules.ENTRY, rules.REQUEST, 'mark'):        # the database of a day before the move
            frappe.db.table(doctype).clear()
        self.files.rows.pop('f3')       # its record is not in that database either
        service.work()                  # the night job goes on meanwhile; it finds files without bytes, and tells
        self.assertIn('file-archive-deliver', ALERTS)
        names = [p.name for p in self.copies('a')]
        looked = found.copies()
        self.assertEqual((sorted(c['copy'] for c in looked['unknown']), looked['adopted'], looked['left']), (sorted(names), 0, 3))
        answer = found.copies(adopt=True)
        self.assertEqual((answer['adopted'], answer['left']), (2, 1))
        self.assertEqual([p.name for p in self.copies('a')], names)      # nothing is ever deleted
        self.assertEqual(found.copies(adopt=True)['adopted'], 0)
        self.bring('f1'), self.bring('f2'), service.work()
        self.assertEqual(self.files.bytes, {'f1': self.TEXT, 'f2': content('two', 2500)})
        # The other way round: the database says "in the archive", and the file is here.
        frappe.db.table(rules.ENTRY)[self.entry('f1').name].update(state=rules.AWAY)
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['state'], 'here')
        service.work()
        self.assertEqual((self.entry('f1').state, len(self.copies('a'))), (rules.HERE, 3))

    def test_two_people_ask_and_both_are_told(self):
        self.assertEqual(api.state('links', '["f1"]'),
                         {'ok': True, 'files': {'f1': {'state': 'archived', 'until': None, 'open': ''}}})
        self.assertEqual(self.bring(), {'ok': True, 'state': 'asked'})
        self.assertEqual(self.bring(user='priya@example.com'), {'ok': True, 'state': 'coming'})
        self.assertEqual(self.bring(), {'ok': True, 'state': 'coming'})
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['state'], 'coming')
        self.assertEqual(api.news()['news'], [])
        self.assertEqual(service.work().returned, 1)
        self.assertEqual(self.files.bytes['f1'], self.TEXT)
        until = str(NOW[0] + timedelta(days=30))
        for user in ('ravi@example.com', 'priya@example.com'):
            frappe.session.user = user
            [message] = api.news()['news']
            self.assertEqual((message['event'], message['name'], message['until']), ('arrived', 'Plan.pdf', until))
            self.assertEqual(api.seen(message['id']), {'ok': True})
            self.assertEqual(api.news()['news'], [])
        self.assertEqual(api.state('links', ['f1'])['files']['f1'], {'state': 'here', 'until': until, 'open': ''})
        self.assertEqual(api.ask('links', 'f1')['state'], 'here')

    def test_after_its_days_it_goes_back_without_being_sent_again(self):
        self.bring()
        service.work()
        before = [p.stat().st_mtime_ns for s in 'ab' for p in self.copies(s)]
        NOW[0] += timedelta(days=29)
        service.work()
        self.assertIn('f1', self.files.bytes)
        NOW[0] += timedelta(days=2)
        self.assertEqual(service.work().moved, 1)
        self.assertEqual((self.files.bytes, self.entry('f1').state), ({}, rules.AWAY))
        self.assertEqual([p.stat().st_mtime_ns for s in 'ab' for p in self.copies(s)], before)
        # And it can be asked for again by the same person.
        self.assertEqual(self.bring()['state'], 'asked')
        service.work()
        self.assertEqual([n['event'] for n in api.news()['news']], ['arrived'])

    def test_a_damaged_copy_gives_way_to_the_other_and_is_mended(self):
        for how in ('bit', 'cut', 'gone'):
            for store in 'ab':
                with self.subTest(how=how, store=store):
                    self.damage(store, how)
                    self.bring()
                    self.assertEqual(service.work().returned, 1)
                    self.assertEqual(self.files.bytes['f1'], self.TEXT)
                    NOW[0] += timedelta(days=31)
                    service.work()          # both copies are read again before it goes, and a bad one is sent anew
                    self.assertEqual(self.files.bytes, {})
                    sealer = sealing.Sealer([KEY])
                    for each in 'ab':
                        name = self.entry('f1').copy_name
                        self.assertEqual(b''.join(sealer.open(name, stores.FolderStore(self.path(each)).get(name))), self.TEXT)

    def test_one_store_away_the_other_serves(self):
        os.rename(self.path('a'), self.path('a-away'))
        self.bring()
        report = service.work()
        self.assertEqual((report.returned, self.files.bytes.get('f1')), (1, self.TEXT))

    def test_a_store_without_its_mark_is_neither_believed_nor_written(self):
        """The share is not mounted (an empty folder), or another installation's store hangs there."""
        for number, mark in enumerate((None, 'f' * 32)):
            with self.subTest(mark=mark):
                self.setUp()        # f1 is in the archive
                shutil.rmtree(self.path('a'))
                os.makedirs(self.path('a'))
                if mark:
                    Path(self.path('a'), stores.MARK).write_text(mark)
                good = self.copies('b')[0].read_bytes()
                self.copies('b')[0].write_bytes(b'damaged')
                self.bring()
                self.assertEqual(service.work().undelivered[0][1], 'store_missing')      # not: lost
                self.assertEqual(self.entry('f1')['problem'], 'store_missing')
                self.copies('b')[0].write_bytes(good)
                NOW[0] += timedelta(hours=2)
                self.assertEqual(service.work().returned, 1)
                self.assertEqual(self.files.bytes['f1'], self.TEXT)
                self.assertEqual(self.copies('a'), [])

    def test_both_copies_damaged_is_said_and_hands_over_nothing(self):
        self.damage('a'), self.damage('b', 'cut')
        self.bring()
        report = service.work()
        self.assertEqual((report.returned, report.undelivered[0][1]), (0, 'both_copies_wrong'))
        self.assertEqual(self.files.bytes, {})
        self.assertEqual([n['event'] for n in api.news()['news']], ['failed'])
        self.assertEqual(ALERTS['file-archive-deliver']['title'], service.ALERTS['deliver'])

    def test_copies_swapped_with_another_file_do_not_open(self):
        self.files.add('f2', content('other', 2500))
        service.work()
        names = [self.entry(n).copy_name for n in ('f1', 'f2')]
        for store in 'ab':
            one, two = (Path(self.path(store), 'copies', n[:2], n) for n in names)
            first = one.read_bytes()
            one.write_bytes(two.read_bytes()), two.write_bytes(first)
        self.bring()
        self.assertEqual(service.work().undelivered[0][1], 'both_copies_wrong')
        self.assertEqual(self.files.bytes, {})

    def test_late_is_told_once_and_still_tried(self):
        NOW[0] = datetime(2030, 1, 11, 9, 0)
        self.bring()
        for store in 'ab':
            os.rename(self.path(store), self.path(store + '-away'))
        service.tick()
        self.assertEqual(QUEUED, [])            # by day nothing is urgent yet
        NOW[0] += timedelta(hours=20)
        service.tick()
        self.assertEqual(len(QUEUED), 1)
        service.work()
        self.assertNotIn('file-archive-deliver', ALERTS)
        NOW[0] += timedelta(hours=4)
        service.tick()
        self.assertIn('file-archive-deliver', ALERTS)
        [message] = api.news()['news']
        self.assertEqual(message['event'], 'late')
        api.seen(message['id'])
        service.tick()
        self.assertEqual(api.news()['news'], [])
        for store in 'ab':
            os.rename(self.path(store + '-away'), self.path(store))
        self.assertEqual(service.work().returned, 1)    # 09:00: outside the quiet hours, because it is urgent
        self.assertEqual([n['event'] for n in api.news()['news']], ['arrived'])
        self.assertNotIn('file-archive-deliver', ALERTS)

    def test_by_day_only_the_urgent_ones_come(self):
        NOW[0] = datetime(2030, 1, 11, 9, 0)
        self.bring()
        self.files.add('f2', b'old too')
        self.assertEqual((service.work().returned, self.files.bytes), (0, {'f2': b'old too'}))

    def test_the_regular_check_finds_and_mends(self):
        self.damage('b')
        NOW[0] += timedelta(days=181)
        report = service.work()
        self.assertEqual((report.checked, len(report.mended)), (1, 1))
        self.assertEqual(service.work().checked, 0)
        # While the good copy cannot be sent, it is not counted as checked.
        self.damage('a')
        NOW[0] += timedelta(days=181)

        def full(store, name, source, size):
            raise stores.StoreFull('full')
        with mock.patch.object(stores.FolderStore, 'put', full):
            report = service.work()
        self.assertEqual((report.checked, len(report.single)), (0, 1))
        self.assertEqual(self.entry('f1').problem, 'one_copy_only')
        NOW[0] += timedelta(days=1)
        self.assertEqual(len(service.work().mended), 1)

    def test_when_the_file_is_deleted_both_copies_go(self):
        self.bring()
        del self.files.rows['f1']
        service.forget('links', 'f1')
        frappe.db.commit()
        self.assertEqual(api.ask('links', 'f1'), {'ok': False, 'code': 'not_found'})
        self.assertEqual(service.work().deleted, 1)
        self.assertEqual(self.copies('a') + self.copies('b'), [])
        self.assertEqual((self.entry('f1').state, self.entry('f1').file_name, api.news()['news']), (rules.DELETED, '', []))

    def test_a_deletion_that_was_undone_deletes_nothing(self):
        service.forget('links', 'f1')
        frappe.db.rollback()
        service.work()
        self.assertEqual((len(self.copies('a')), self.entry('f1').state), (1, rules.AWAY))

    def test_a_file_deleted_without_telling_us_is_found_by_the_check(self):
        del self.files.rows['f1']
        NOW[0] += timedelta(days=181)
        service.work(), service.work()
        self.assertEqual(self.copies('a') + self.copies('b'), [])

    def test_a_kind_that_cannot_answer_deletes_nothing(self):
        def down(item):
            raise ConnectionError('database')
        NOW[0] += timedelta(days=181)
        with mock.patch.object(self.files, 'look', down):
            service.work()
        self.assertEqual((len(self.copies('a')), self.entry('f1').state), (1, rules.AWAY))

    def test_switched_off_again_it_still_brings_back_and_deletes(self):
        frappe.db.singles['archive_links'] = '0'
        self.files.add('f2', b'old')
        self.bring()
        self.assertEqual((service.work().returned, self.files.bytes.get('f2')), (1, b'old'))
        service.forget('links', 'f1')
        self.assertEqual(service.work().deleted, 1)

    def test_an_older_key_still_opens_and_a_missing_one_is_not_damage(self):
        frappe.conf['file_archive']['keys'] = [OLD_KEY]
        self.bring()
        self.assertEqual(service.work().undelivered[0][1], 'key_missing')
        self.assertIn('file-archive-deliver', ALERTS)       # at once: nothing in the archive opens without its key
        self.assertEqual(api.news()['news'], [])
        frappe.conf['file_archive']['keys'] = [OLD_KEY, KEY]
        NOW[0] += timedelta(hours=2)
        self.assertEqual(service.work().returned, 1)


class Calls(Case):
    def setUp(self):
        super().setUp()
        self.files.add('f1', b'one')
        self.start()
        service.work()

    def test_who_may_not_open_it_learns_nothing(self):
        self.files.refuse.add('eve@example.com')
        frappe.session.user = 'eve@example.com'
        self.assertEqual(api.ask('links', 'f1'), api.ask('links', 'no such file'))
        self.assertEqual(api.state('links', ['f1', 'nothing']), {'ok': True, 'files': {}})
        # Rights lost between the asking and the arrival: no name is told.
        self.files.refuse.clear()
        self.bring(user='eve@example.com')
        service.work()
        self.files.refuse.add('eve@example.com')
        self.assertEqual(api.news()['news'], [])
        frappe.session.user = 'Guest'
        for call in (lambda: api.ask('links', 'f1'), lambda: api.state('links', '[]'), api.news, lambda: api.seen('x'),
                     api.entries):
            with self.assertRaises(frappe.PermissionError):
                call()

    def test_where_a_file_is_opened(self):
        link = 'f1_' + 'ab01' * 16
        asked = []
        self.files.link_for = lambda item, user: asked.append((item, user)) or link
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['open'], '')         # not while it is away
        self.bring(), service.work()
        self.assertEqual([n['open'] for n in api.news()['news']], ['/received-file?id=' + link])
        self.assertEqual(api.state('links', ['f1'])['files']['f1']['open'], '/received-file?id=' + link)
        for bad in ('https://evil.example.com/x', '//evil.example.com', '/\\evil.example.com', 'x', '/a b', '/a\n', '/\u00e9', None, 7):
            with mock.patch.object(links.Links, 'open_path', lambda self, item, bad=bad: bad):
                self.assertEqual(api.news()['news'][0]['open'], '', repr(bad))
        self.assertEqual(set(asked), {('f1', frappe.session.user)}, 'an address of this person only')
        link = 'a"><script>' + link
        self.assertEqual(api.news()['news'][0]['open'], '')

    def test_refusals(self):
        for kind in ('mail', 'drive', 'other', None, ['links']):
            self.assertEqual(api.ask(kind, 'f1') if not isinstance(kind, list) else api.ask('x', 'f1'),
                             {'ok': False, 'code': 'not_available'})
        for item in (None, '', 'x' * 141, 'a\nb', 7):
            self.assertEqual(api.ask('links', item)['code'], 'not_found')
        for ids in ('no json', '{}', ['f'] * 101, None):
            self.assertEqual(api.state('links', ids)['code'], 'too_many')
        frappe.db.singles['archive_asks_per_day'] = '1'
        self.files.add('f2', b'two')
        service.work()
        self.assertEqual((self.bring('f1')['state'], self.bring('f2').get('code')), ('asked', 'too_many'))
        [key] = frappe.db.table(rules.REQUEST)
        frappe.session.user = 'priya@example.com'
        self.assertEqual(api.seen(key)['code'], 'not_found')

    def test_the_administrators_see_names_but_not_of_private_files(self):
        self.assertEqual(api.entries()['code'], 'not_allowed')
        self.bring()
        with mock.patch.object(links.Links, 'old_files', lambda *a: [
                {'id': 'p1', 'name': 'Payslip.pdf', 'made_at': NOW[0] - timedelta(days=2000), 'size': 2,
                 'person': 'priya@example.com', 'private': True}] if a[2] < 'p1' else []):
            self.files.add('p1', b'pp', name='Payslip.pdf')
            NOW[0] += timedelta(minutes=1)
            service.work()
        self.assertNotIn('Payslip', json.dumps(frappe.db.now, default=str))
        frappe.session.user = 'admin@example.com'
        found = {row['name']: row for row in api.entries()['entries']}
        self.assertEqual(set(found), {'', 'Plan.pdf'})
        self.assertEqual(found['']['person'], 'priya@example.com')

    def test_records_are_written_by_the_archive_only(self):
        doc = types.SimpleNamespace(flags={}, is_new=lambda: True)
        with self.assertRaises(frappe.PermissionError):
            guards.write(doc)
        with self.assertRaises(frappe.PermissionError):
            guards.keep(doc)
        doc.flags['file_archive_service'] = True
        guards.write(doc)
        doc.is_new = lambda: False
        with self.assertRaises(frappe.PermissionError):
            guards.write(doc)


class SetUp(Case):
    def test_the_same_place_twice_is_refused(self):
        conf = frappe.conf['file_archive']
        conf['stores'][1]['path'] = self.path('a')
        with self.assertRaises(stores.SamePlace):
            service.setup()
        # One place under two names: the first one's mark is found in the second.
        conf['stores'][1]['path'] = self.path('b')
        shutil.rmtree(self.path('b'))
        real = stores.FolderStore._path
        with mock.patch.object(stores.FolderStore, '_path', lambda s, n: real(stores.FolderStore(self.path('a')), n)), \
                mock.patch.object(stores.FolderStore, 'device', lambda s: s.path):
            with self.assertRaises(stores.SamePlace):
                service.setup()
        s3 = dict(type='s3', bucket='abc', access_key='x', secret_key='y')
        with self.assertRaises(stores.SamePlace):
            stores.apart(stores.make(dict(s3, url='https://Store.example.com')),
                         stores.make(dict(s3, url='https://store.example.com:9000', bucket='other')))

    def test_one_machine_under_two_names_or_with_two_shares_is_one_place(self):
        names = {'nas': '192.0.2.7', 'nas.example.com': '192.0.2.7', 'other.example.com': '192.0.2.9'}

        def resolve(host, _port):
            if host in names or host in names.values():
                return [(2, 1, 6, '', (names.get(host, host), 0))]
            raise OSError('no such name')
        line = '36 25 0:52 / {} rw,relatime shared:1 - {} {} rw,vers=4.2{}\n'
        mounts = ('25 1 8:1 / / rw - ext4 /dev/sda1 rw\n' + line.format('/mnt/a', 'nfs4', 'nas:/pool/one', ',addr=192.0.2.7')
                  + line.format('/mnt/b\\040two', 'nfs4', 'nas.example.com:/pool/two', '')
                  + line.format('/mnt/c', 'cifs', '//other.example.com/files', '')
                  + line.format('/mnt/docker', 'nfs4', ':/pool/three', ',addr=192.0.2.7'))
        with mock.patch.object(stores.socket, 'getaddrinfo', resolve):
            served = {path: stores._served_by(mounts, path) for path in
                      ('/mnt/a/archive', '/mnt/b two', '/mnt/c/x', '/mnt/docker', '/srv', '/mnt/another')}
            self.assertEqual((served['/srv'], served['/mnt/another']), (set(), set()))
            self.assertTrue(served['/mnt/a/archive'] & served['/mnt/b two'] & served['/mnt/docker'])
            self.assertFalse(served['/mnt/a/archive'] & served['/mnt/c/x'])
            s3 = dict(type='s3', bucket='abc', access_key='x', secret_key='y')
            one, alias, address, other = (stores.make(dict(s3, url=f'https://{host}')) for host in
                                          ('nas', 'nas.example.com', '192.0.2.7', 'other.example.com'))
            stores.apart(one, other)
            for same in (alias, address):
                with self.assertRaises(stores.SamePlace):
                    stores.apart(one, same)
            folder = stores.FolderStore(self.path('a'))
            with mock.patch.object(stores.FolderStore, 'machines', lambda s: served['/mnt/a/archive']):
                with self.assertRaises(stores.SamePlace):       # the share and the bucket of one machine
                    stores.apart(folder, alias)
                stores.apart(folder, other)

    def test_two_folders_of_one_disk_are_one_place(self):
        with mock.patch.object(stores.FolderStore, 'device', lambda s: 1), self.assertRaises(stores.SamePlace):
            service.setup()
        self.start()
        self.files.add('f1', b'text')
        with mock.patch.object(stores.FolderStore, 'device', lambda s: 1):      # both shares hang on one disk now
            report = service.work()
        self.assertEqual((report.moved, report.stores), (0, [(1, 'same_place')]))
        self.assertIn('f1', self.files.bytes)

    def test_a_folder_on_the_servers_own_disk_is_refused(self):
        with mock.patch.object(stores.FolderStore, 'device', lambda s: os.stat(SITE[0]).st_dev if s.path.endswith('b') else 1):
            with self.assertRaises(stores.SamePlace):
                service.setup()

    def test_the_real_disk_number(self):
        mock.patch.stopall()
        self.assertEqual(ORIGINAL_DEVICE(stores.FolderStore(self.path('a'))), os.stat(self.path('b')).st_dev)
        with self.assertRaises(stores.StoreMissing):
            ORIGINAL_DEVICE(stores.FolderStore(self.path('nothing')))

    def test_set_up_twice_is_fine_and_another_store_is_noticed(self):
        self.assertEqual(self.start()['kinds'], {'links': 'ready', 'mail': 'no_safe_way', 'drive': 'no_safe_way'})
        ids = service.store_ids()
        service.setup()
        self.assertEqual(service.store_ids(), ids)
        self.assertEqual(self.copies('a') + self.copies('b'), [])       # the test copies are gone
        frappe.conf['file_archive']['stores'].reverse()
        with self.assertRaises(stores.StoreMissing):
            service.setup()

    def test_a_lost_store_is_replaced_and_filled_again(self):
        self.files.add('f1', content(1, 2500))
        self.start()
        service.work()
        shutil.rmtree(self.path('b')), os.mkdir(self.path('b'))
        with self.assertRaises(stores.StoreMissing):
            service.setup()
        with self.assertRaises(ValueError):
            service.setup(replace=1)            # that one is not lost
        service.setup(replace=2)
        self.assertEqual(len(service.work().mended), 1)
        self.assertEqual(len(self.copies('b')), 1)

    def test_a_profile_with_a_mistake_says_which_part_and_no_value(self):
        good = frappe.conf['file_archive']
        for change, code in (({'stores': good['stores'][:1]}, 'stores_wrong'),
                             ({'stores': [{'type': 'folder', 'path': 'relative'}] * 2}, 'stores_wrong'),
                             ({'stores': [{'type': 'folder', 'path': '/x', 'more': 1}] * 2}, 'stores_wrong'),
                             ({'keys': []}, 'keys_wrong'), ({'keys': ['c2hvcnQ=']}, 'keys_wrong'),
                             ({'keys': ['not base64']}, 'keys_wrong')):
            frappe.conf = {'file_archive': {**good, **change}}
            with self.assertRaises(service.NotSetUp) as raised:
                service._profile()
            self.assertEqual(str(raised.exception), code)

    def test_a_kind_without_a_safe_way_cannot_be_switched_on(self):
        self.start()
        frappe.db.singles.update({'archive_mail': '1', 'archive_drive': '1', 'archive_links': '0'})
        self.assertEqual(service.moving(), [])
        with mock.patch.object(links.Links, 'ready', lambda self: False):
            self.assertEqual(service.why_not('links'), 'module_missing')
        self.assertIsNone(service.why_not('links'))

    def test_the_settings_page(self):
        from erpnext_drive_integrations.file_archive.doctype.file_archive_settings.file_archive_settings import \
            FileArchiveSettings
        page = FileArchiveSettings()
        page.get = lambda key: page.__dict__.get(key)
        page.set = lambda key, value: page.__dict__.update({key: value})
        defaults = {s['key']: s['default'] for s in (*rules.SETTINGS, *rules.TIMES, *rules.SWITCHES)}
        page.__dict__.update(defaults, store_1='forged')
        page.validate()
        self.assertEqual(page.store_1, '')
        page.archive_links = 1
        with self.assertRaisesRegex(frappe.ValidationError, 'stores_not_set_up'):
            page.validate()
        self.start(on=False)
        page.validate()
        page.archive_drive = 1
        with self.assertRaisesRegex(frappe.ValidationError, 'no_safe_way'):
            page.validate()


ORIGINAL_DEVICE = stores.FolderStore.device


class Rules(unittest.TestCase):
    def test_every_setting_has_its_default_on_the_page_and_its_range(self):
        fields = SCHEMA[rules.SETTINGS_DOCTYPE]
        for spec in (*rules.SETTINGS, *rules.TIMES, *rules.SWITCHES):
            self.assertEqual(fields[spec['key']]['default'], str(spec['default']))
        good = {s['key']: s['default'] for s in (*rules.SETTINGS, *rules.TIMES, *rules.SWITCHES)}
        self.assertEqual(rules.checked(good), good)
        for spec in rules.SETTINGS:
            for value in (spec['low'] - 1, spec['high'] + 1, '', None, 'x', True):
                with self.assertRaises(ValueError):
                    rules.checked({**good, spec['key']: value})
                self.assertEqual(rules.in_force({spec['key']: value})[spec['key']], spec['default'])
        for bad in ({'archive_quiet_to': '22:00'}, {'archive_quiet_to': '22:59'}, {'archive_quiet_from': '24:00'}):
            with self.assertRaises(ValueError):
                rules.checked({**good, **bad})
            self.assertEqual(rules.in_force(bad)['archive_quiet_to'], '06:00')
        self.assertEqual(rules.in_force({}), good)
        self.assertEqual(rules.in_force({'archive_links': 'yes'})['archive_links'], 0)

    def test_quiet_hours_pass_midnight(self):
        on = rules.in_force({})
        at = lambda hour, minute=0: datetime(2030, 1, 10, hour, minute)
        self.assertEqual([rules.quiet(at(*t), on) for t in ((21, 59), (22, 0), (0, 0), (5, 59), (6, 0), (12, 0))],
                         [False, True, True, True, False, False])
        self.assertEqual(rules.night(at(23), on), rules.night(at(23) + timedelta(hours=6), on))
        day = {**on, 'archive_quiet_from': '12:00', 'archive_quiet_to': '14:00'}
        self.assertEqual([rules.quiet(at(h), day) for h in (11, 12, 13, 14, 23)], [False, True, True, False, False])

    def test_an_ask_is_always_served_or_urgent_within_a_day(self):
        """However short the quiet hours are, a request gets its turn before the 24 hours are over."""
        self.assertLess(rules.URGENT_HOURS, rules.DUE_HOURS)

    def test_the_guide_names_every_setting_and_code(self):
        text = (ROOT / 'docs/guides/file-archive.md').read_text(encoding='utf-8')
        source = ''.join((ROOT / 'erpnext_drive_integrations/file_archive' / name).read_text(encoding='utf-8')
                         for name in ('engine.py', 'service.py'))
        codes = {'store_missing', 'store_full', 'store_error', 'copy_wrong', 'no_room_here', 'in_use', 'original_missing',
                 'both_copies_wrong', 'put_back_wrong', 'one_copy_only', 'copy_mended', 'not_deleted', 'same_place',
                 'damaged_here', 'gone_here', 'key_missing', 'no_profile', 'stores_wrong', 'keys_wrong', 'stores_not_set_up', 'module_missing', 'no_safe_way'}
        for code in codes:
            self.assertIn(f"'{code}'", source)
        for name in (*codes, *rules.REFUSALS, *(s['key'] for s in (*rules.SETTINGS, *rules.TIMES, *rules.SWITCHES))):
            self.assertIn(f'`{name}`', text)


class Sealing(unittest.TestCase):
    def test_every_change_is_noticed(self):
        sealer = sealing.Sealer([KEY])
        with mock.patch.object(sealing, 'PIECE', 10):
            sealed = b''.join(sealer.seal('n', [b'0123456789' * 3 + b'x']))
            self.assertEqual(len(sealed), sealing.sealed_size(31))
            self.assertEqual(b''.join(sealer.open('n', [sealed[:3], sealed[3:50], sealed[50:]])), b'0123456789' * 3 + b'x')
            for position in range(len(sealed)):
                bad = bytearray(sealed)
                bad[position] ^= 1
                with self.assertRaises((sealing.Damaged, sealing.NoKey)):
                    b''.join(sealer.open('n', [bytes(bad)]))
            for end in range(len(sealed)):
                with self.assertRaises(sealing.Damaged):
                    b''.join(sealer.open('n', [sealed[:end]]))
            head, one = sealing.HEADER, 10 + sealing.TAG
            swapped = sealed[:head] + sealed[head + one:head + 2 * one] + sealed[head:head + one] + sealed[head + 2 * one:]
            for bad, name in ((swapped, 'n'), (sealed + b'x', 'n'), (sealed, 'other')):
                with self.assertRaises(sealing.Damaged):
                    b''.join(sealer.open(name, [bad]))
            with self.assertRaises(sealing.NoKey):
                b''.join(sealing.Sealer([OLD_KEY]).open('n', [sealed]))
            self.assertNotEqual(sealed, b''.join(sealer.seal('n', [b'0123456789' * 3 + b'x'])))


# ---------- an S3 server of our own ----------

class Bucket(http.server.BaseHTTPRequestHandler):
    things, versioning, refuse = {}, 'Enabled', None

    def log_message(self, *_):
        pass

    def answer(self, status, body=b''):
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, code):
        self.answer(status, f'<?xml version="1.0"?><Error><Code>{code}</Code></Error>'.encode())

    def handle_one(self):
        path, _, query = self.path.partition('?')
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        stamp = datetime.strptime(self.headers['x-amz-date'], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
        port = self.server.server_port
        ours = stores.S3Store(f'http://127.0.0.1:{port}', 'archive', 'access', 'secret').headers(
            self.command, path, query, hashlib.sha256(body).hexdigest(), now=stamp)
        if self.headers['Authorization'] != ours['Authorization']:
            return self.error(403, 'SignatureDoesNotMatch')
        if self.refuse:
            return self.error(*self.refuse)
        if query.startswith('list-type=2') or query.startswith('continuation-token='):
            asked = dict(urllib.parse.parse_qsl(query))
            keys = sorted(k for k in (p.split('/', 2)[2] for p in self.things) if k.startswith(asked['prefix']))
            start = int(asked.get('continuation-token') or 0)
            more = f'<NextContinuationToken>{start + 1}</NextContinuationToken>' if start + 1 < len(keys) else ''
            return self.answer(200, f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>'
                                    f'{str(bool(more)).lower()}</IsTruncated>{more}'
                                    f'{"".join(f"<Contents><Key>{k}</Key></Contents>" for k in keys[start:start + 1])}'
                                    '</ListBucketResult>'.encode())
        if query == 'versioning=':
            return self.answer(200, f'<VersioningConfiguration><Status>{self.versioning}</Status></VersioningConfiguration>'
                               .encode())
        if self.command == 'PUT':
            self.things[path] = body
        elif self.command == 'DELETE':
            if self.refuse_delete:
                return self.error(*self.refuse_delete)
            self.things.pop(path, None)
            return self.answer(204)
        elif path not in self.things:
            return self.error(404, 'NoSuchKey')
        return self.answer(200, self.things[path] if self.command == 'GET' else b'')

    refuse_delete = None
    do_GET = do_PUT = do_DELETE = handle_one


class S3(Case):
    def setUp(self):
        super().setUp()
        Bucket.things, Bucket.refuse, Bucket.versioning = {}, None, 'Enabled'
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Bucket)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.conf = {'type': 's3', 'url': f'http://127.0.0.1:{self.server.server_port}', 'bucket': 'archive',
                     'access_key': 'access', 'secret_key': 'secret', 'prefix': 'erp/files'}
        frappe.conf['file_archive']['stores'][1] = self.conf

    def test_a_copy_the_bucket_no_longer_has_counts_as_deleted(self):
        self.files.add('f1', content(1, 2500))
        self.start(), service.work()
        service.forget('links', 'f1')
        frappe.db.commit()
        for refusal, deleted in (((404, 'NoSuchBucket'), 0), ((404, ''), 0), ((500, 'InternalError'), 0), ((404, 'NoSuchKey'), 1)):
            with self.subTest(refusal), mock.patch.object(Bucket, 'refuse_delete', refusal):
                self.assertEqual(service.work().deleted, deleted)
            NOW[0] += timedelta(hours=1, minutes=1)
        self.assertEqual((self.entry('f1').state, ALERTS), (rules.DELETED, {}))

    def test_a_file_goes_and_comes_back_through_the_bucket(self):
        self.files.add('f1', content(1, 2500))
        self.assertEqual(self.start()['keeps_deleted'], [None, True])
        self.assertEqual(service.work().moved, 1)
        name = self.entry('f1').copy_name
        self.assertEqual(sorted(Bucket.things), sorted([f'/archive/erp/files/{stores.MARK}',
                                                        f'/archive/erp/files/copies/{name[:2]}/{name}']))
        self.files.add('f2', b'two'), self.files.add('f3', b'three')
        service.work()
        self.assertEqual(sorted(stores.make(self.conf).names()), sorted(p.name for p in self.copies('a')))      # page by page
        self.assertEqual(found.copies()['unknown'], [])
        shutil.rmtree(self.path('a'))
        self.bring()
        self.assertEqual(service.work().returned, 1)
        self.assertEqual(self.files.bytes['f1'], content(1, 2500))
        os.mkdir(self.path('a'))

    def test_every_refusal_has_its_meaning(self):
        store = stores.make(self.conf)
        self.start()
        with self.assertRaises(stores.NoCopy):
            b''.join(store.get('0' * 32))
        for refuse, wanted in (((507, 'XMinioStorageFull'), stores.StoreFull), ((404, 'NoSuchBucket'), stores.StoreMissing),
                               ((403, 'AccessDenied'), stores.StoreError), ((307, 'TemporaryRedirect'), stores.StoreError),
                               ((500, '<b>odd</b>'), stores.StoreError), ((404, ''), stores.StoreError)):
            Bucket.refuse = refuse
            with self.assertRaises(wanted) as raised:
                store.put('0' * 32, io.BytesIO(b'x'), 1)
            self.assertNotIn('secret', str(raised.exception))
            self.assertNotIsInstance(raised.exception, stores.NoCopy)
        self.assertIsNone(store.keeps_deleted())
        Bucket.refuse, Bucket.versioning = None, 'Suspended'
        self.assertFalse(store.keeps_deleted())
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(stores.StoreMissing):
            store.mark()

    def test_a_wrong_key_is_refused(self):
        with self.assertRaises(stores.StoreError):
            stores.make(dict(self.conf, secret_key='wrong')).mark()

    def test_addresses_that_are_not_a_store(self):
        for change in ({'url': 'ftp://x'}, {'url': 'https://u:p@x'}, {'url': 'https://x/path'}, {'bucket': '../x'},
                       {'prefix': '../up'}, {'secret_key': ''}, {'unknown': 1}):
            with self.assertRaises(ValueError):
                stores.make({**self.conf, **change})

    def test_the_signature_is_the_one_amazon_publishes(self):
        """The example "GET Object" of AWS's documentation of Signature Version 4 (a published example key)."""
        store = stores.S3Store('https://examplebucket.s3.amazonaws.com', 'examplebucket', 'AKIAIOSFODNN7EXAMPLE',
                               'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY')
        found = store.headers('GET', '/test.txt', '', hashlib.sha256(b'').hexdigest(),
                              now=datetime(2013, 5, 24, tzinfo=timezone.utc), extra={'range': 'bytes=0-9'})
        self.assertTrue(found['Authorization'].endswith(
            'Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41'))


class Links(unittest.TestCase):
    def test_the_adapter_waits_for_its_module(self):
        with mock.patch.object(links, 'MODULE', 'erpnext_drive_integrations.file_archive.rules'):
            self.assertFalse(links.Links().ready())
        with mock.patch.object(links, 'MODULE', 'erpnext_drive_integrations.file_archive.nothing'):
            self.assertFalse(links.Links().ready())

    def test_what_is_gone_is_gone(self):
        with mock.patch.object(links.Links, '_files', lambda self: Files()):
            with self.assertRaises(kinds.Gone):
                b''.join(links.Links().read('x'))


if __name__ == '__main__':
    unittest.main()
