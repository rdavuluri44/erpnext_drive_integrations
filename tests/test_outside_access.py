"""People from outside who may only read, for a time and for chosen projects (P414): the real modules on a small Frappe whose tables are
real SQL tables, so the project limit is proven on the question the database gets.

These checks fail if anything but our few calls opens for such an account; if a record, a line, a sum, a count, a search, a payment or a
line of the ledger of another project, or of none, is shown; if pay is; if the access goes on after its end although no job ran; if one
person can ask, confirm and approve; if somebody is let in while the sign-in service says no; if a file leaves as a file; or if a word that is
not agreed reaches anybody.

OUTSIDE_APPS=<folder with the sources of the installed apps> lets the two checks over every kind and every call run over those too.
"""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
ZONE = 'UTC'
START = datetime(2030, 1, 4, 10, 0, tzinfo=timezone.utc)
CLOCK = [START]
HEAD, HER, ADMIN, ADMIN2 = 'head@x', 'asker@x', 'admin@x', 'admin2@x'
MEENA, LEELA = 'meena@audit.example', 'leela@audit.example'
SOURCES = [ROOT / APP, *(Path(each) for each in os.environ.get('OUTSIDE_APPS', '').split(os.pathsep) if each)]


GONE = set()        # departments and projects that were deleted since


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


def kinds():
    """{name: its JSON} of every kind of record in the sources."""
    found = {}
    for source in SOURCES:
        for path in source.rglob('doctype/*/*.json'):
            if path.stem == path.parent.name:
                data = json.loads(path.read_text(encoding='utf-8'))
                if data.get('doctype') == 'DocType':
                    found[data['name']] = data
    return found


OURS = {name: data for name, data in kinds().items() if name.startswith('Outside Access')}


class Doc(Row):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        dict.__setitem__(self, 'flags', Row())
        for key, value in list(self.items()):
            if isinstance(value, list):
                self[key] = [row if isinstance(row, Row) else Row(row) for row in value]
        dict.__setitem__(self, 'meta', types.SimpleNamespace(has_field=lambda field: field in ('api_key', 'new_password', 'role_profiles')))

    def set(self, key, value):
        self[key] = [Row(each) for each in value] if isinstance(value, list) else value

    def get_doc_before_save(self):
        return self.get('_before')

    def insert(self, **_):
        FRAPPE.hooks(self, 'validate')
        self['name'] = self.get('name') or self.get('email') or FRAPPE.next_name()
        DB.write(self, new=True)
        FRAPPE.written(self)
        return self

    def save(self, **_):
        before = FRAPPE.get_doc(self['doctype'], self['name'])
        dict.__setitem__(self, '_before', before)
        if not self.flags.ignore_links and GONE & {self.get('department'), *(row.get('project') for row in self.get('projects') or ())}:
            raise Invalid('Could not find it')           # as Frappe does: every link, also one that did not change
        FRAPPE.hooks(self, 'validate')
        DB.write(self)
        FRAPPE.written(self)

    def get_full_path(self):
        return FILES + '/' + self['file_url'].rsplit('/', 1)[1]


class Database:
    """Tables on demand; the filters of frappe.get_all become SQL."""

    def __init__(self):
        self.con = sqlite3.connect(':memory:')
        self.con.row_factory = sqlite3.Row
        self.after_commit = types.SimpleNamespace(add=lambda work: self.waiting.append(work))
        self.waiting, self.tables = [], {}

    def make(self, name, fields):
        if name not in self.tables:
            self.tables[name] = ['name', 'parent', 'parenttype', 'parentfield', 'idx', 'docstatus', 'creation']
            self.con.execute(f'CREATE TABLE `tab{name}` (`name`, `parent`, `parenttype`, `parentfield`, `idx`, `docstatus` DEFAULT 1, `creation` DEFAULT "")')
        for field in fields:
            if field not in self.tables[name]:
                self.tables[name].append(field)
                self.con.execute(f'ALTER TABLE `tab{name}` ADD COLUMN `{field}`')

    def put(self, table, **values):
        self.make(table, values)
        self.con.execute(f'INSERT INTO `tab{table}` ({",".join(f"`{k}`" for k in values)}) VALUES ({",".join("?" * len(values))})', list(values.values()))

    def write(self, doc, new=False):
        plain = {k: v for k, v in doc.items() if k not in ('doctype', 'flags', 'meta', '_before') and not isinstance(v, (list, dict))}
        plain = {k: str(v) if isinstance(v, (date, datetime)) else v for k, v in plain.items()}
        self.make(doc['doctype'], plain)
        self.con.execute(f'DELETE FROM `tab{doc["doctype"]}` WHERE name=?', (doc['name'],))
        self.put(doc['doctype'], **plain)
        children = {'people': 'Outside Access Person', 'projects': 'Outside Access Project', 'roles': 'Has Role'}
        for field, table in children.items():
            if isinstance(doc.get(field), list):
                self.make(table, [])
                self.con.execute(f'DELETE FROM `tab{table}` WHERE parent=? AND parentfield=?', (doc['name'], field))
                for i, row in enumerate(doc[field], 1):
                    row['name'] = row.get('name') or FRAPPE.next_name()
                    self.put(table, **{**row, 'parent': doc['name'], 'parentfield': field, 'parenttype': doc['doctype'], 'idx': i})

    def sql(self, query, params=None, as_dict=False):
        self.asked.append(query)
        query = query.replace(' FOR UPDATE', '')
        if isinstance(params, dict):
            query = re.sub(r'%\((\w+)\)s', r':\1', query)
        else:
            query = query.replace('%s', '?')
        rows = self.con.execute(query, params or ()).fetchall()
        return [Row(dict(row)) for row in rows] if as_dict else [tuple(row) for row in rows]
    asked = []

    @staticmethod
    def where(filters):
        parts, values = ['1=1'], []
        for key, want in ({'name': filters} if isinstance(filters, str) else filters or {}).items():
            op, value = want if isinstance(want, (list, tuple)) else ('=', want)
            if op in ('in', 'not in'):
                parts.append(f'`{key}` {op} ({",".join("?" * len(value))})')
                values += list(value)
            else:
                parts.append(f'COALESCE(`{key}`, 0)=?' if value == 0 else f'`{key}`{op}?')
                values.append(value)
        return ' AND '.join(parts), values

    def all(self, table, filters=None, fields=None, pluck=None, **_):
        self.make(table, [pluck] if pluck else fields or [])
        self.make(table, {'name': 0} if isinstance(filters, str) else filters or {})
        where, values = self.where(filters)
        rows = [Row(dict(row)) for row in self.con.execute(f'SELECT * FROM `tab{table}` WHERE {where} ORDER BY rowid', values)]
        return [row[pluck] for row in rows] if pluck else [Row({key: row[key] for key in fields or ['name']}) for row in rows]

    def get_value(self, table, filters, fields='name', as_dict=False, **_):
        one = isinstance(fields, str)
        rows = self.all(table, filters, [fields] if one else fields)
        return None if not rows else rows[0][fields] if one else rows[0]

    def exists(self, table, filters):
        rows = self.all(table, filters)
        return rows[0]['name'] if rows else None

    def count(self, table, filters=None):
        return len(self.all(table, filters))

    def set_value(self, table, name, values, value=None, **_):
        values = values if isinstance(values, dict) else {values: value}
        self.make(table, values)
        self.con.execute(f'UPDATE `tab{table}` SET {",".join(f"`{k}`=?" for k in values)} WHERE name=?', [*values.values(), name])

    def delete(self, table, filters):
        self.make(table, filters)
        where, values = self.where(filters)
        self.con.execute(f'DELETE FROM `tab{table}` WHERE {where}', values)

    def table_exists(self, table):
        if self.broken:
            raise RuntimeError('the database is away')
        return table in self.tables
    broken = False

    def commit(self):
        self.con.commit()
        for work in self.waiting:
            work()
        self.waiting.clear()

    def rollback(self, **_):
        self.con.rollback()
        self.waiting.clear()


class Refusal(Exception):
    pass


class Denied(Refusal):
    pass


class NotSignedIn(Refusal):
    pass


class Invalid(Refusal):
    pass


class Leads(Exception):
    """As werkzeug's HTTPException with a redirect."""
    def get_response(self):
        return self


def make_frappe():
    frappe = types.ModuleType('frappe')
    frappe.PermissionError, frappe.AuthenticationError, frappe.ValidationError = Denied, NotSignedIn, Invalid
    frappe.db, frappe.names = DB, [0]
    cache, expires = {}, {}
    frappe.enqueue = lambda path, **values: getattr(__import__(path.rpartition('.')[0], fromlist=['x']), path.rpartition('.')[2])(**values)
    frappe.cache = types.SimpleNamespace(make_key=str, set=lambda key, value, nx, ex: key not in cache and not cache.update({key: value}), get_value=cache.get, set_value=lambda key, value, **_: cache.__setitem__(key, value), delete_value=lambda key: cache.pop(key, None),
                                         incr=lambda key: cache.update({key: cache.get(key, 0) + 1}) or cache[key], expire=lambda key, seconds: expires.__setitem__(key, seconds))
    frappe.expires = expires
    frappe.session = Row(user='Guest', sid='sid')
    frappe.form_dict = {}
    frappe.local = types.SimpleNamespace(response={}, login_manager=types.SimpleNamespace(logout=lambda: OUT.append(frappe.session.user)))
    frappe.request = types.SimpleNamespace(path='/', method='GET')
    frappe.headers = {}
    frappe.get_request_header = lambda name, default=None: frappe.headers.get(name, default)

    def throw(text, error=Invalid, **_):
        raise error(text)

    def next_name():
        frappe.names[0] += 1
        return f'n{frappe.names[0]}'

    def get_doc(kind, name=None, **_):
        if isinstance(kind, dict):
            return Doc(kind)
        rows = DB.con.execute(f'SELECT * FROM `tab{kind}` WHERE name=?', (name,)).fetchall()
        doc = Doc({**dict(rows[0]), 'doctype': kind})
        for field, table in {'Outside Access': (('people', 'Outside Access Person'), ('projects', 'Outside Access Project')), 'User': (('roles', 'Has Role'),)}.get(kind, ()):
            doc[field] = [Row(dict(row)) for row in DB.con.execute(f'SELECT * FROM `tab{table}` WHERE parent=? AND parentfield=? ORDER BY idx', (name, field))]
        return doc

    def hooks(doc, event):
        from erpnext_drive_integrations.outside_access import guards
        guards.document(doc, event)
        if doc['doctype'] == 'User':
            guards.account(doc, event)
        if doc['doctype'].startswith('Outside Access') and not doc.flags.outside_access:
            raise Denied('server_only')

    def written(doc):
        from erpnext_drive_integrations.outside_access import readers
        if doc['doctype'] == 'Outside Access':
            readers.forget()
    frappe.throw, frappe.next_name, frappe.get_doc, frappe.hooks, frappe.written = throw, next_name, get_doc, hooks, written
    frappe.get_all = DB.all
    frappe.get_roles = lambda user: [row['role'] for row in DB.all('Has Role', {'parent': user}, ['role'])]
    frappe.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
    frappe.whitelist = lambda **_: lambda work: work
    frappe.log_error = lambda title=None, message=None: LOGGED.append(title)
    frappe.sendmail = lambda **values: MAILS.append(values)
    frappe.clear_cache = lambda **_: None
    frappe.get_traceback = lambda: ''
    tables = {'Sales Invoice': ['Sales Invoice Item', 'Sales Taxes and Charges'], 'Payment Entry': ['Payment Entry Reference', 'Payment Entry Deduction']}
    frappe.get_meta = lambda kind: types.SimpleNamespace(has_field=lambda field: field in DB.tables.get(kind, ()),
                                                         get_table_fields=lambda: [Row(options=name) for name in tables.get(kind, ())])
    frappe.get_site_path = lambda *parts: FILES
    # A record of every kind is shared with everybody. As in frappe/share.py; the real one is asked by tools/new_site/outside_readers.py.
    frappe.share = types.ModuleType('frappe.share')
    frappe.conf = Row(host_name='https://erp.example.com')
    limiter = types.ModuleType('frappe.rate_limiter')
    limiter.rate_limit = lambda **_: lambda work: work

    def get_shared(doctype, user=None, rights=None, *, filters=None, limit=None):
        return ['shared']

    def get_shared_doctypes(user=None):
        return ['Sales Order']
    frappe.share.get_shared, frappe.share.get_shared_doctypes = get_shared, get_shared_doctypes
    frappe.defaults = types.SimpleNamespace(get_global_default=lambda key: 'Unformat')
    frappe.utils = types.ModuleType('frappe.utils')
    frappe.utils.today = lambda: str(CLOCK[0].date())
    frappe.utils.now_datetime = lambda: CLOCK[0].replace(tzinfo=None)
    frappe.utils.get_system_timezone = lambda: ZONE
    frappe.utils.formatdate = str
    frappe.utils.get_datetime = lambda value: datetime.fromisoformat(str(value))
    password = types.ModuleType('frappe.utils.password')
    password.encrypt = lambda text: 'locked:' + text[::-1]

    def decrypt(kept):
        if not kept.startswith('locked:'):
            raise ValueError('another key')
        return kept[7:][::-1]
    password.decrypt = decrypt
    frappe.clear_messages = lambda: None
    model, document = types.ModuleType('frappe.model'), types.ModuleType('frappe.model.document')
    document.Document = object
    return frappe, {'frappe': frappe, 'frappe.utils': frappe.utils, 'frappe.utils.password': password, 'frappe.model': model, 'frappe.model.document': document, 'frappe.rate_limiter': limiter}


SETTINGS = {'outside_days': 30, 'outside_days_most': 90, 'outside_session_hours': 8, 'outside_idle_minutes': 15, 'outside_report_rows': 1000}


class SignIn:
    """The sign-in service's side, as the interface with it says (portal/outside_signin.py)."""

    def __init__(self):
        self.people, self.calls, self.away, self.no = {}, [], False, None

    def _ask(self, *call):
        self.calls.append(call)
        if self.away or call[1:2] == (self.no,):
            raise RuntimeError('unavailable')

    def admit(self, user, starts, ends, case, ways):
        self._ask('admit', user)
        old = self.people.get(user)
        ended = not old or not old['active'] or int(CLOCK[0].timestamp()) >= old['ends']
        keeps = old and old['has_key'] and (not ended or old['active'] and starts <= old['ends'])       # one that joins keeps its passkey
        self.people[user] = {'starts': starts, 'ends': ends, 'case': case, 'active': True, 'has_key': bool(keeps), 'ways': ways}

    def dismiss(self, user):
        self._ask('dismiss', user)
        if user in self.people:
            self.people[user].update(active=False, has_key=False)

    def state(self, user):
        self._ask('state', user)
        one = self.people.get(user)
        return one and {**one, 'keys': one.get('keys') or (one['ways'] if one['has_key'] else [])}

    def invite(self, user, place='laptop', new_key=False):
        self._ask('invite', user, place, new_key)
        self.people[user]['has_key'] = False
        return f'https://signin.example/once?<{user}>'

    def tidy(self):
        self._ask('tidy')


class Base(unittest.TestCase):
    def setUp(self):
        global DB, FRAPPE, OUT, LOGGED, MAILS, FILES, TOLD
        CLOCK[0], OUT, LOGGED, MAILS, TOLD = START, [], [], [], []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        FILES = folder.name
        DB = Database()
        self.addCleanup(DB.con.close)
        FRAPPE, modules = make_frappe()
        for name, data in OURS.items():
            DB.make(name, [f['fieldname'] for f in data['fields'] if not f['fieldtype'].startswith('Table')])
        for table, fields in (('User', ['enabled', 'user_type', 'full_name', 'email', 'send_welcome_email', 'first_name', 'middle_name', 'last_name', 'api_key', 'new_password']), ('Employee', ['user_id', 'status', 'department', 'company_email', 'personal_email', 'prefered_email']),
                              ('Has Role', ['role']), ('Project', []), ('File', ['file_url']), ('Department', ['company']),
                              ('Email Queue', ['reference_doctype', 'reference_name', 'status', 'message'])):
            DB.make(table, fields)
        self.signin, self.session = SignIn(), {'created': int(START.timestamp()), 'browser': 'b1'}
        self.ended = []
        registry = types.SimpleNamespace(execute=lambda query, values: self.ended.append(values[0]))
        context = mock.MagicMock()
        context.__enter__.return_value = registry
        from tests_outside_names import call_names  # noqa: F401 - only to fail early when the helper is missing
        sso = types.ModuleType(f'{APP}.portal.sso')
        sso.enabled, sso.current_record = lambda: True, lambda: self.session
        sso.end_sessions = lambda user: self.ended.append(user)
        sso.registry = lambda: context

        def redirect(url):
            raise Leads(url)
        sso.redirect = redirect
        source = (ROOT / APP / 'portal/sso.py').read_text(encoding='utf-8')
        exec('import re\n' + source[source.index("CALL = re.compile"):source.index('\ndef from_outside')], sso.__dict__)  # noqa: S102 - the real ones
        ownership = types.ModuleType(f'{APP}.custom_hr.ownership')
        ownership.full_name = ownership.short = str
        ownership.secret = lambda purpose: 'a secret of this site for ' + purpose
        ownership.tell = lambda people, code, line=None, **_: TOLD.append((sorted(people), line)) or len(people)
        settings = types.ModuleType(f'{APP}.custom_hr.app_settings')
        self.settings = dict(SETTINGS)
        settings.value = self.settings.__getitem__
        settings.alert = lambda key, **_: self.alerts.append(key)
        self.alerts = []
        self.head_is_admin, self.phone, self.signed = False, True, []

        def guard(action, doctype=None, name=None):
            if not self.phone:
                raise Denied('phone_only')
            self.signed.append((action, doctype, name))
        self.codes = []

        def typed_reason(reason):
            if len(reason) < 5:
                raise Denied('reason_needed')
            return reason

        def keep(user, record, page, key, before, after, reason):
            self.codes.append(types.SimpleNamespace(user=user, setting_page=page, setting_key=key, new_value=after, reason=reason))
            return {'qr': '<svg/>'}
        computer = types.SimpleNamespace(VALUE_MAX=4000, typed_reason=typed_reason, limited=lambda *_: lambda work: work, keep=keep,
                                         require_admin_computer=lambda outside=False: (FRAPPE.session.user, {}))
        admin_phone = types.SimpleNamespace(refuse_changed=lambda: FRAPPE.throw('stale_decision', Denied))
        named = {'sso': sso, 'outside_signin': self.signin}
        portal = types.ModuleType(f'{APP}.portal')
        portal.__dict__.update(named)
        self.heads = {HEAD: {'Accounts'}}
        hr = types.ModuleType(f'{APP}.custom_hr')
        parts = {'ownership': ownership, 'app_settings': settings, 'presence': types.SimpleNamespace(guard=guard), 'computer_changes': computer, 'admin_phone': admin_phone,
                 'access': types.SimpleNamespace(works_here=lambda user: True),
                 'installed': types.SimpleNamespace(heads=lambda: self.heads),
                 'administrators': types.SimpleNamespace(holders=lambda: [ADMIN, ADMIN2] + [HEAD] * self.head_is_admin),
                 'owner_rules': types.SimpleNamespace(one_account=lambda a, b: bool(a) and bool(b) and a.casefold() == b.casefold())}
        hr.__dict__.update(parts)
        modules.update({f'{APP}.portal': portal, f'{APP}.custom_hr': hr, **{f'{APP}.portal.{k}': v for k, v in named.items()},
                        **{f'{APP}.custom_hr.{k}': v for k, v in parts.items()}})
        for name in [each for each in sys.modules if each.startswith(f'{APP}.outside_access')]:
            del sys.modules[name]
        patch = mock.patch.dict(sys.modules, modules)
        patch.start()
        self.addCleanup(patch.stop)
        import importlib
        load = lambda name: importlib.import_module(f'{APP}.outside_access.{name}')
        self.rules, self.texts, self.readers, self.guards, self.reading, self.pages, self.service, self.api = (
            load(name) for name in ('rules', 'texts', 'readers', 'guards', 'reading', 'pages', 'service', 'api'))
        self.addCleanup(lambda: [sys.modules.pop(name) for name in list(sys.modules) if name.startswith(f'{APP}.outside_access')])
        self.guard, self.browser = load('door'), load('browser_key')
        self.signed_call, self.browser.signed = self.browser.signed, lambda record, path: None        # tests/test_outside_browser.py asks the real one
        self.readers.clock = lambda: int(CLOCK[0].timestamp())
        for user in (HEAD, HER, ADMIN, ADMIN2, 'other@x'):
            DB.put('User', name=user, enabled=1, user_type='System User', full_name=user)
            DB.put('Employee', name='E-' + user, user_id=user, status='Active', department='Accounts' if user in (HEAD, HER) else 'Works')
        for project in ('A', 'B', 'C'):
            DB.put('Project', name=project)
        DB.commit()

    def as_(self, user):
        FRAPPE.session.user = user

    def yes(self, name):
        """As a person does it: the code on the computer, then the key phone (custom_hr/computer_changes.py, tests/test_computer_changes.py)."""
        self.api.question(name)
        self.service.approve(self.codes[-1], FRAPPE.session.user, '')

    def refused(self, code, work, /, *args, **kwargs):
        FRAPPE.local.response.clear()
        with self.assertRaises(Refusal) as caught:
            work(*args, **kwargs)
        self.assertEqual(FRAPPE.local.response.get('code'), code, caught.exception)

    def ask(self, by=HER, people=(MEENA,), projects=('A',), kinds=('orders', 'invoices', 'payments', 'receipts', 'ledger'), first='2030-01-05', last='2030-01-20', reads_on=None):
        self.as_(by)
        return self.api.ask(list(people), 'Audit firm', list(projects), list(kinds), first, last, 'Yearly audit', reads_on)['name']

    def let_in(self, **values):
        name = self.ask(**values)
        self.as_(HEAD)
        self.yes(name)
        self.as_(ADMIN)
        self.yes(name)
        DB.commit()
        return name

    def door(self, path, method='POST', user=MEENA, form=None):
        self.as_(user)
        FRAPPE.request.path, FRAPPE.request.method, FRAPPE.form_dict = path, method, form or {}
        FRAPPE.local.outside_reader = None
        FRAPPE.local.outside_roles = FRAPPE.local.outside_maybe = FRAPPE.local.outside_told = None
        self.guard.request()

    def call(self, what, /, **values):
        self.door('/api/method/' + self.guards.API + what)
        found = getattr(self.api, what)(**values)
        DB.commit()         # as Frappe does at the end of a POST
        return found

    def during(self, days=2):
        CLOCK[0] = START + timedelta(days=days)
        self.session['created'] = int(CLOCK[0].timestamp())


class Asking(Base):
    def test_the_words_hold_nobody_back(self):
        """They are in use as proposed and reviewed later (owner, 29 December 2026). What holds an access back is its two answers."""
        name = self.ask()
        self.assertEqual((DB.get_value('Outside Access', name, 'state'), MAILS, self.signin.people), (self.rules.ASKED, [], {}))
        self.as_(HEAD)
        self.yes(name)
        self.assertEqual((DB.get_value('Outside Access', name, 'state'), MAILS, self.signin.people), (self.rules.CONFIRMED, [], {}), 'the head alone lets nobody in')

    def test_head_then_another_administrator_then_the_whole_team(self):
        name = self.ask(people=(MEENA, LEELA))
        self.assertEqual(TOLD[-1][0], [HEAD])
        self.as_(ADMIN)
        self.refused('head_only', self.yes, name)      # the head has not said yes
        for other in (HER, 'other@x', ADMIN):
            self.as_(other)
            self.refused('head_only', self.yes, name)
        self.as_(HEAD)
        self.yes(name)
        self.assertEqual(TOLD[-1][0], [ADMIN2, ADMIN])
        self.assertIsNone(self.readers.reader(MEENA), 'no account before the approval')
        self.as_(ADMIN)
        self.yes(name)
        for user in (MEENA, LEELA):
            doc = FRAPPE.get_doc('User', user)
            self.assertEqual((doc.first_name, doc.enabled, doc.user_type, [row.role for row in doc.roles]), (user, 1, 'Website User', ['Outside Reader']))
        starts, ends = int(datetime(2030, 1, 5, tzinfo=timezone.utc).timestamp()), int(datetime(2030, 1, 21, tzinfo=timezone.utc).timestamp())
        self.assertEqual([(p['starts'], p['ends'], p['case']) for p in self.signin.people.values()], [(starts, ends, name)] * 2)

    def test_nobody_approves_what_they_asked_or_confirmed(self):
        self.head_is_admin = True
        name = self.ask(by=HEAD)
        self.assertEqual(DB.get_value('Outside Access', name, 'state'), 'Confirmed', "the head's own request needs no second yes of the head")
        self.assertEqual(TOLD[-1][0], [ADMIN2, ADMIN], 'not sent to whoever asked (owner, 28 December 2026)')
        self.as_(HEAD)
        self.assertEqual([(row['may_answer'], row['may_withdraw']) for row in self.api.cases()['items']], [(False, True)])
        self.refused('another_administrator', self.yes, name)
        self.as_(HER)
        self.refused('administrator_only', self.yes, name)
        self.as_(ADMIN)
        self.yes(name)
        self.refused('answered_already', self.yes, name)

    def test_a_yes_is_given_on_the_key_phone_and_an_end_from_anywhere(self):
        waits = self.ask()
        self.phone = False
        for call in (lambda: self.api.invite_again(waits, MEENA), lambda: self.api.release(MEENA)):
            self.as_(ADMIN)
            with self.assertRaisesRegex(Denied, 'phone_only'):
                call()
        self.assertFalse({'confirm', 'approve', 'refuse'} & set(vars(self.api)), 'a yes has no call of its own')
        self.as_(HEAD)
        self.api.question(waits)
        self.assertEqual(DB.get_value('Outside Access', waits, 'state'), 'Asked')
        self.as_(HER)
        self.api.withdraw(waits)
        self.phone = True
        runs = self.ask(by=HEAD)
        self.as_(ADMIN)
        self.yes(runs)
        self.phone = False
        self.api.stop(runs)
        self.assertFalse(self.readers.reader(MEENA)['runs'])

    def test_what_the_key_phone_shows_and_what_it_covers(self):
        name = self.ask()
        self.as_(HEAD)
        self.api.question(name)
        code = self.codes[-1]
        self.assertEqual(code.new_value, f'Audit firm\n{MEENA}\nA\nSales Order, Purchase Order, Sales Invoice, Purchase Invoice, Payment Entry, Purchase Receipt, Delivery Note\nOwn laptop\n2030-01-05 - 2030-01-20')
        self.assertEqual(self.service.about(code), ('Outside Access', '', None))
        for field, other in (('new_value', code.new_value.replace('Sales Order, ', '')), ('reason', 'something else'), ('setting_key', 'n999')):
            wrong = types.SimpleNamespace(**{**vars(code), field: other})
            with self.assertRaisesRegex(Denied, 'stale_decision'):
                self.service.approve(wrong, HEAD, '')
        for user in (HER, 'other@x'):
            self.as_(user)
            self.refused('head_only', self.service.approve, code, user, '')
        self.as_(HEAD)
        self.service.approve(code, HEAD, '')
        self.refused('another_administrator' if self.head_is_admin else 'administrator_only', self.service.about, code)

    def test_a_request_nobody_answered_closes_after_its_last_day(self):
        name = self.ask()
        CLOCK[0] = datetime(2030, 1, 20, 23, 0, tzinfo=timezone.utc)
        self.service.tick()
        self.assertEqual(DB.get_value('Outside Access', name, 'state'), 'Asked', 'its last day is not over')
        CLOCK[0] = datetime(2030, 1, 21, 0, 1, tzinfo=timezone.utc)
        self.service.tick()
        self.assertEqual(DB.get_value('Outside Access', name, 'state'), 'Unanswered')
        self.as_(HEAD)
        self.refused('answered_already', self.yes, name)
        self.assertIsNone(self.readers.reader(MEENA))

    def test_a_record_that_cannot_be_read_stops_no_staff_and_changes_no_account(self):
        def broken():
            raise RuntimeError('no such table')
        self.as_(HEAD)
        with mock.patch.object(self.readers, 'everybody', broken):
            LOGGED.clear()
            self.assertFalse(self.readers.is_outside(HEAD))
            self.readers.is_outside(HEAD)
            self.assertEqual(len(LOGGED), 1, 'written down, once in a request')
            doc = Doc(doctype='User', name=HEAD, roles=[{'role': 'Accounts User'}], user_type='System User')
            self.guards.account(doc, 'validate')
            self.assertEqual((doc.roles, doc.user_type), ([{'role': 'Accounts User'}], 'System User'), 'its roles stay')
            self.guards.account(Doc(doctype='User', name='new@x', roles=[]), 'validate')
            DB.put(self.rules.PERSON, name='p', parent='c', parenttype=self.rules.CASE, user='out@x', released=0)
            self.assertTrue(self.readers.is_outside('Out@x'))
            self.assertFalse(self.readers.is_outside('buyer@x'), 'in no access')

    def test_a_head_who_was_replaced_since_does_not_count(self):
        name = self.ask(by=HEAD)
        self.heads = {'other@x': {'Accounts'}}
        self.as_(ADMIN)
        self.refused('head_changed', self.yes, name)

    def test_what_is_wrong_with_a_request(self):
        for code, values in (('address_wrong', {'people': ['meena']}), ('address_wrong', {'people': ['a@b']}), ('address_missing', {'people': []}),
                             ('address_has_account', {'people': ['other@x.example']}), ('days_wrong', {'first': '2030-01-03'}), ('days_wrong', {'last': '2030-01-04', 'first': '2030-01-05'}),
                             ('too_many_days', {'last': '2030-04-05'}), ('projects_missing', {'projects': ['Z']}), ('projects_missing', {'projects': []}), ('kinds_missing', {'kinds': ['salary']})):
            if code == 'address_has_account':
                DB.put('User', name='other@x.example', enabled=1)
            self.refused(code, self.ask, **values)
        self.ask(last='2030-04-04')      # 90 days
        self.refused('address_reads_already', self.ask, first='2030-02-01', last='2030-02-02')
        self.heads = {}
        self.refused('no_head', self.ask, people=[LEELA])
        self.refused('outside_closed', self.ask, by='Guest')

    def test_nobody_is_let_in_when_the_signin_service_fails_for_one_of_them(self):
        name = self.ask(by=HEAD, people=(MEENA, LEELA))
        DB.commit()
        self.signin.no = LEELA
        self.as_(ADMIN)
        self.refused('signin_service_unavailable', self.yes, name)
        self.assertEqual(DB.get_value('Outside Access', name, 'state'), 'Confirmed')
        self.assertFalse(DB.exists('User', MEENA))
        self.assertFalse(self.signin.people[MEENA]['active'])
        self.assertIsNone(self.readers.reader(MEENA))
        self.signin.no = None
        self.yes(name)
        self.assertTrue(DB.exists('User', MEENA))

    def test_refused_and_taken_back(self):
        name = self.ask()
        self.as_('other@x')
        self.refused('head_only', self.api.stop, name)
        self.refused('outside_closed', self.api.withdraw, name)
        self.as_(HEAD)
        self.api.stop(name)
        self.assertEqual(TOLD[-1][0], [HER])
        self.refused('answered_already', self.yes, name)
        again = self.ask()
        self.as_(HER)
        self.api.withdraw(again)
        self.assertEqual(DB.get_value('Outside Access', again, 'state'), 'Withdrawn')

    def test_the_link_is_sent_once_and_never_logged(self):
        self.let_in()
        self.service.tick()
        self.service.tick()
        self.assertEqual([mail['recipients'] for mail in MAILS], [[MEENA]])
        self.assertRegex(MAILS[0]['message'], r'href="https://erp\.example\.com/outside-start#[0-9a-f]{64}"')
        self.assertNotIn('signin.example', MAILS[0]['message'], 'the link of the sign-in service goes to the browser only')
        self.assertFalse(any('outside-start' in str(line) for line in LOGGED))
        self.assertEqual((MAILS[0]['redact_message_after_send'], MAILS[0]['reference_doctype']), (True, 'Outside Access'), 'and does not stay in the mail queue')

    def test_a_mail_that_failed_keeps_no_link_in_the_queue(self):
        for name, about, status in (('q1', 'Outside Access', 'Error'), ('q2', 'Outside Access', 'Not Sent'), ('q3', 'Task', 'Error')):
            DB.put('Email Queue', name=name, reference_doctype=about, reference_name='x', status=status, message='link')
        self.service.tick()
        self.assertEqual([row['message'] for row in DB.all('Email Queue', None, ['message'])], ['', 'link', 'link'])

    def test_a_form_or_an_import_changes_no_request(self):
        name = self.let_in()
        self.as_(ADMIN)
        doc = FRAPPE.get_doc('Outside Access', name)
        doc.ends = 9_999_999_999
        with self.assertRaises(Denied):
            doc.save()

    def test_who_sees_which_request(self):
        name = self.ask()
        for user, items, answers in ((HER, 1, False), (HEAD, 1, True), (ADMIN, 0, None), ('other@x', 0, None)):
            self.as_(user)
            found = self.api.cases()['items']
            self.assertEqual(len(found), items, user)
            if items:
                self.assertEqual((found[0]['name'], found[0]['may_answer']), (name, answers))


class Door(Base):
    def setUp(self):
        super().setUp()
        self.name = self.let_in()
        self.during()

    def test_only_our_calls_open_and_only_as_a_post(self):
        for name in ('mine', 'still', 'records', 'totals', 'record', 'ledger', 'attachment', 'notes', 'note_keep', 'note_drop'):
            path = '/api/method/' + self.guards.API + name
            self.door(path)
            self.refused('outside_closed', self.door, path, 'GET')
            self.refused('outside_closed', self.door, path, 'POST', form={'cmd': 'frappe.client.insert'})
            for wrong in (path.replace('/method/', '/v1/method/'), path.replace('/method/', '/v2/method/'), path + '/x'):
                self.refused('outside_closed', self.door, wrong)
        for name in ('ask', 'confirm', 'approve', 'stop', 'cases', 'invite_again', 'withdraw', 'refuse', 'release'):
            self.refused('outside_read_only', self.door, '/api/method/' + self.guards.API + name)

    def test_every_call_and_every_address_of_every_app_is_refused(self):
        from tests_outside_names import call_names
        names = call_names(SOURCES)
        self.assertGreater(len(names), 300)
        ways_out = set(self.guards.CALLS) | {'logout', 'web_logout', 'frappe.handler.logout', 'frappe.handler.web_logout', f'{APP}.portal.sso.finish_logout', f'{APP}.portal.sso.backchannel'}
        self.assertLessEqual({f'{APP}.outside_access.api.mine', f'{APP}.portal.sso.finish_logout'}, names)
        for name in sorted(names - ways_out):
            for way in ('GET', 'POST'):
                with self.assertRaises(Denied, msg=name):
                    self.door('/api/method/' + name, way)

    def test_the_desk_and_its_tabs_are_closed(self):
        """P369: an outside reader has no Desk, no chat and no mail, so what a person keeps for the tabs under Chat is neither read nor written."""
        call = f'/api/method/{APP}.chat_rooms.desk_tabs.'
        self.refused('outside_closed', self.door, call + 'get', 'GET')
        for name in ('get', 'save_chat'):
            self.refused('outside_read_only', self.door, call + name, 'POST')
            self.door(call + name, 'GET' if name == 'get' else 'POST', HEAD)

    def test_every_kind_of_record_is_refused_for_reading_and_writing(self):
        found = kinds()
        self.assertGreater(len(found), 60)
        for name in found:
            for path in (f'/api/resource/{name}', f'/api/resource/{name}/x', f'/api/v2/document/{name}', f'/api/v2/document/{name}/x/method/submit', f'/desk/{name}', f'/app/{name}'):
                for way in ('GET', 'POST', 'PUT', 'DELETE'):
                    with self.assertRaises(Denied, msg=path):
                        self.door(path, way)
            doc = Doc(doctype=name, name='x')
            self.assertFalse(self.guards.may(doc, 'read', MEENA))
            self.assertEqual(self.guards.rows(MEENA, doctype=name), '1=0')
            if name not in self.guards.WRITTEN:
                for event in ('before_insert', 'validate', 'before_submit', 'before_cancel', 'on_trash'):
                    with self.assertRaises(Denied, msg=name):
                        self.guards.document(doc, event)
        self.assertTrue(self.guards.may(Doc(doctype='Task'), 'read', HEAD))
        self.assertEqual(self.guards.rows(HEAD, doctype='Task'), '')

    def test_nothing_is_shared_with_them_and_the_company_goes_on_sharing(self):
        share = FRAPPE.share
        self.door('/desk', 'GET', HEAD)
        for name in (*kinds(), 'A kind of a later app'):
            for asked in (lambda: share.get_shared(name, MEENA), lambda: share.get_shared(name, user=MEENA.upper(), rights=['write'], limit=1)):
                self.assertEqual(asked(), [], name)
            self.assertEqual(share.get_shared(name, HEAD), ['shared'])
        self.assertEqual((share.get_shared_doctypes(MEENA), share.get_shared_doctypes(user=MEENA), share.get_shared_doctypes(HEAD)), ([], [], ['Sales Order']))
        self.as_(MEENA)
        self.assertEqual((share.get_shared('Task'), share.get_shared_doctypes(), share.get_shared('Task', HEAD)), ([], [], ['shared']))
        self.as_(HEAD)
        self.assertEqual((share.get_shared('Task'), share.get_shared('Task', 'Guest'), share.get_shared('Task', 'Administrator')), (['shared'],) * 3)
        CLOCK[0] = START + timedelta(days=400)
        self.assertEqual(share.get_shared('Task', MEENA), [], 'after the end too')

    def test_shares_are_closed_once_in_every_process_before_anything_else(self):
        theirs = FRAPPE.share.get_shared
        for first in (lambda: self.door('/desk', 'GET', 'Guest'), lambda: (self.as_(HEAD), self.guard.job('x')), lambda: self.guard.may(Doc(doctype='Task'), 'read', HEAD)):
            FRAPPE.share.get_shared = theirs
            first()
            ours = FRAPPE.share.get_shared
            self.assertIs(ours.__wrapped__, theirs)
            first()
            self.assertIs(FRAPPE.share.get_shared, ours, 'not one around the other')

    def test_every_app_asks_for_shares_where_they_are_closed(self):
        """With OUTSIDE_APPS: a function taken by name out of frappe/share.py would be Frappe's own still, and one that is gone would close nothing."""
        taken, found = [], ''
        for source in SOURCES:
            for path in source.rglob('*.py'):
                text = path.read_text(encoding='utf-8', errors='replace')
                if re.search(r'from frappe\.share import[^\n]*(?:\([^)]*)?\bget_shared', text) and '/test' not in path.as_posix():
                    taken.append(str(path))
                if path.as_posix().endswith('/frappe/share.py'):
                    found = text
        self.assertEqual(taken, [])
        if found:
            self.assertIn('def get_shared(doctype, user=None,', found)
            self.assertIn('def get_shared_doctypes(user=None)', found)

    # Who reads the table of shares itself, and how often. docs/upstream-customizations.md (FRAPPE-OUTSIDE-READERS) says what each is.
    READ_SHARES = {'frappe/share.py': 6, 'frappe/utils/user.py': 1, 'frappe/desk/doctype/event/event.py': 1, 'frappe/flow/api/api.py': 1,
                   'insights/permissions.py': 1, 'insights/api/list_filters.py': 1, 'insights/api/workbooks.py': 3,
                   'insights/insights/doctype/insights_dashboard_v3/insights_dashboard_v3.py': 2,
                   # only to take back the share of a former helper; no part of Frappe HR uses this file yet (the next test)
                   'hrms/hr/doctype/employee_onboarding/onboarding_activities.py': 1}

    def test_who_reads_the_table_of_shares_is_known(self):
        """With OUTSIDE_APPS: such a place does not ask the two functions that are closed. A new one is looked at before it is written down here."""
        reads = re.compile(r'''(?:get_all|get_list|get_values?|exists|count|get_query|DocType)\(\s*(?:doctype=|table=)?["']DocShare["']|(?:from|join)\s+[`"]?tabDocShare\b''', re.I)
        for text in ('frappe.get_all(\n "DocShare", {})', "frappe.qb.DocType('DocShare')", 'SELECT name\nFROM `tabDocShare`', 'LEFT JOIN tabDocShare s'):
            self.assertRegex(text, reads)
        found = {}
        for source in SOURCES[1:]:
            for path in source.rglob('*.py'):
                name = path.relative_to(source).as_posix()
                many = len(reads.findall(path.read_text(encoding='utf-8', errors='replace')))
                if many and not re.search(r'(^|/)((tests?|patches)/|test_)', name):
                    found[name] = many
        if SOURCES[1:]:
            self.assertEqual(found, self.READ_SHARES)

    def test_frappe_hrs_new_onboarding_list_is_still_not_in_use(self):
        """With OUTSIDE_APPS: once in use it shares a person's onboarding with whoever gets a task in it, without asking for the right to share."""
        uses = re.compile(r'\bOnboardingActivities\b|onboarding_activities\s+import|import\s+onboarding_activities')
        self.assertRegex('class EmployeeOnboarding(OnboardingActivities, EmployeeBoardingController):', uses)
        found = [str(path) for source in SOURCES[1:] for path in source.rglob('*.py')
                 if path.name != 'onboarding_activities.py' and uses.search(path.read_text(encoding='utf-8', errors='replace'))]
        self.assertEqual(found, [], 'look at who gets such a share, then change this test and the register (FRAPPE-OUTSIDE-READERS)')

    def test_files_pages_and_other_ways(self):
        for path in ('/desk', '/app', '/private/files/a.pdf', '/files/a.pdf', '/backups/x', '/me', '/orders', '/printview', '/api/method/upload_file',
                     '/api/method/frappe.realtime.get_user_info', '/api/v2/mcp', '/login/x', '/update-password'):
            with self.assertRaises(Denied, msg=path):
                self.door(path, 'GET')
        for path in ('/login', '/signed-out', '/api/method/logout'):
            self.door(path, 'GET')

    def test_a_key_a_token_or_a_password_session_opens_nothing(self):
        path = '/api/method/' + self.guards.API + 'mine'
        FRAPPE.headers['Authorization'] = 'token a:b'
        self.refused('outside_closed', self.door, path)
        FRAPPE.headers.clear()
        self.session = None
        self.refused('outside_closed', self.door, path)

    def test_the_end_needs_no_job(self):
        path = '/api/method/' + self.guards.API + 'mine'
        CLOCK[0] = datetime(2030, 1, 20, 23, 59, 59, tzinfo=timezone.utc)
        self.session['created'] = int(CLOCK[0].timestamp()) - 60
        self.door(path)
        CLOCK[0] += timedelta(seconds=1)
        self.refused('outside_ended', self.door, path)
        self.assertEqual((OUT, self.ended), ([MEENA], [MEENA]))
        CLOCK[0] = START
        self.refused('outside_not_yet', self.door, path)

    def test_eight_hours(self):
        path = '/api/method/' + self.guards.API + 'mine'
        CLOCK[0] += timedelta(hours=8, seconds=-1)
        self.door(path)
        CLOCK[0] += timedelta(seconds=1)
        self.refused('outside_sign_in_again', self.door, path)
        self.assertEqual(self.ended, ['b1'], 'this browser only')

    def test_a_record_that_cannot_be_read_opens_nothing_for_them_and_stops_nobody_else(self):
        self.readers.forget()
        DB.broken = True
        self.refused('outside_not_known', self.door, '/api/method/' + self.guards.API + 'mine')
        self.door('/desk', 'GET', HEAD)
        with self.assertRaises(NotSignedIn):
            self.readers.check_signin(MEENA, {})
        self.assertFalse(self.guards.may(Doc(doctype='Task'), 'read', MEENA))
        for guard in (self.guards.document, lambda doc: self.guards.job('x')):
            self.as_(MEENA)
            with self.assertRaises(Denied):
                guard(Doc(doctype='Task'))
            self.as_(HEAD)
            guard(Doc(doctype='Task'))
        self.assertTrue(self.guards.may(Doc(doctype='Task'), 'read', HEAD), 'the company goes on')
        self.assertEqual((self.guards.rows(HEAD), self.guards.rows(MEENA)), ('', '1=0'))

    def test_people_of_the_company_are_not_touched_and_cannot_use_the_calls(self):
        for user in (HEAD, ADMIN, 'Guest', 'Administrator'):
            self.door('/desk', 'GET', user)
            self.door('/api/method/' + self.guards.API + 'mine', user=user)
            self.refused('outside_closed', self.api.mine)

    def test_the_signin_needs_the_record_and_the_token_to_agree(self):
        check, claim = self.readers.check_signin, lambda case: {'unformat_outside': {'case': case}}
        check(MEENA, claim(self.name))
        check(HEAD, {})
        for user, claims in ((MEENA, {}), (MEENA, claim('other')), (HEAD, claim(self.name)), (MEENA, {'unformat_outside': True})):
            with self.assertRaises(NotSignedIn, msg=(user, claims)):
                check(user, claims)
        CLOCK[0] += timedelta(days=60)
        with self.assertRaises(NotSignedIn):
            check(MEENA, claim(self.name))

    @contextlib.contextmanager
    def no_guards(self):
        """guards.py does not load, as with an error in it."""
        package = sys.modules[f'{APP}.outside_access']
        with mock.patch.dict(sys.modules, {f'{APP}.outside_access.guards': None}):
            del package.guards
            try:
                yield
            finally:
                package.guards = self.guards

    def test_a_fault_in_our_own_code_stops_only_outside_readers(self):
        DB.put('User', name='buyer@x', enabled=1, user_type='Website User')
        DB.commit()
        ways = {'the module does not load': self.no_guards(),
                'a fault in it': mock.patch.object(self.guards, 'request', side_effect=TypeError('x'))}
        for what, broken in ways.items():
            with self.subTest(what), broken:
                for user in (HER, HEAD, ADMIN, 'buyer@x', 'Guest', 'Administrator'):
                    self.door('/api/method/frappe.client.save', user=user)
                for user in (MEENA, MEENA.upper()):
                    self.refused('outside_not_known', self.door, '/api/method/' + self.guards.API + 'mine', user=user)
        self.assertEqual(self.alerts, ['outside-door-broken'], 'once an hour')
        self.assertTrue(any('has a fault' in title for title in LOGGED))
        with self.no_guards():
            order = Doc(doctype='Sales Order', name='x')
            for user, mine in ((HER, True), ('buyer@x', True), (MEENA, False)):
                self.as_(user)
                FRAPPE.local.outside_maybe = None
                self.assertEqual((self.guard.may(order), self.guard.rows(), self.guard.may(order, 'read', MEENA)), (mine, '' if mine else '1=0', False))
                self.assertEqual((FRAPPE.share.get_shared('Sales Order'), FRAPPE.share.get_shared('Sales Order', MEENA)), (['shared'] if mine else [], []))
                for work in (lambda: self.guard.document(order, 'validate'), lambda: self.guard.job('x', {}, 'request')):
                    work() if mine else self.refused('outside_not_known', work)
            self.as_(ADMIN)
            self.guard.account(Doc(doctype='User', name=HER, roles=[]), 'validate')
            self.guard.account(Doc(doctype='User', name='new@x', roles=[]), 'validate')
            self.guard.employee(Doc(doctype='Employee', user_id=HER))
            self.guard.employee(Doc(doctype='Employee', user_id=None))
            for work in (lambda: self.guard.account(Doc(doctype='User', name=MEENA, roles=[]), 'validate'), lambda: self.guard.employee(Doc(doctype='Employee', user_id=MEENA))):
                self.refused('outside_not_known', work)
            first = Doc(doctype='User', name='new@x', roles=[Row(role='Outside Reader'), Row(role='Employee')])
            self.guard.account(first, 'validate')
            self.assertEqual([row.role for row in first.roles], ['Employee'])
            with mock.patch.object(DB, 'all', side_effect=RuntimeError('the database is away')):
                self.door('/desk', 'GET', 'Guest')
                self.refused('outside_not_known', self.door, '/desk', 'GET', 'buyer@x')      # nothing tells them apart then
        self.assertEqual((self.guard.ROLE, self.guard.CASE, self.guard.PERSON), (self.rules.ROLE, self.rules.CASE, self.rules.PERSON))

    def test_no_job_runs_in_their_name(self):
        self.as_(MEENA)
        with self.assertRaises(Denied):
            self.guards.job('x')
        self.as_(HEAD)
        self.guards.job('x')

    def test_the_account_cannot_become_another(self):
        self.as_(ADMIN)
        doc = FRAPPE.get_doc('User', MEENA)
        doc.roles.append(Row(role='System Manager'))
        doc.update(user_type='System User', api_key='k', new_password='p')
        doc.save()
        kept = FRAPPE.get_doc('User', MEENA)
        self.assertEqual(([row.role for row in kept.roles], kept.user_type, kept.api_key, kept.new_password), (['Outside Reader'], 'Website User', None, None))
        for event in ('on_trash', 'before_rename'):
            self.refused('outside_account_fixed', self.guards.account, doc, event)
        self.refused('outside_account_fixed', self.guards.account, FRAPPE.get_doc('User', HEAD), 'before_rename', HEAD, MEENA)
        first = Doc(doctype='User', name='new@x', user_type='System User', roles=[{'role': 'System Manager'}, {'role': 'Outside Reader'}])
        self.guards.account(first, 'validate')
        self.assertEqual(([row.role for row in first.roles], first.user_type), (['System Manager'], 'System User'), 'the setup wizard gives every role; this one is taken out')
        self.refused('release_first', self.guards.employee, Doc(doctype='Employee', user_id=MEENA.upper()))
        self.assertEqual(TOLD[-1][0], [ADMIN2, ADMIN], 'HR is not left alone with it')
        told = len(TOLD)
        self.refused('release_first', self.guards.employee, Doc(doctype='Employee', user_id=MEENA))
        self.assertEqual(len(TOLD), told, 'once a day')

    def test_the_role_without_a_record_opens_nothing(self):
        DB.put('User', name='made@x', enabled=1, user_type='System User')
        DB.put('Has Role', name='r1', parent='made@x', role='Outside Reader')
        self.refused('outside_ended', self.door, '/desk', 'GET', 'made@x')


class Records(Base):
    """Three projects: the access is for A. B is another, and one record has none."""

    def setUp(self):
        super().setUp()
        for doctype, spec in self.rules.TYPES.items():
            DB.make(doctype, ['project', 'status', 'party_type', spec['day'], *spec['head'], *spec['whole']])
            if spec['rows']:
                DB.make(spec['rows'], ['project', *spec['line']])
        DB.make('GL Entry', [*self.rules.LEDGER, 'is_cancelled'])
        DB.make('Stock Entry', ['project'])
        DB.make('Stock Entry Detail', ['project'])
        DB.make('Payment Entry Reference', ['reference_doctype', 'reference_name', 'allocated_amount'])
        invoice = lambda name, project, *lines, **more: (
            DB.put('Sales Invoice', **{'name': name, 'project': project, 'docstatus': 1, 'posting_date': '2029-12-01', 'customer_name': 'Customer ' + name, 'grand_total': 100 * len(lines), **more}),
            [DB.put('Sales Invoice Item', name=f'{name}-{i}', parent=name, parenttype='Sales Invoice', idx=i, project=each, item_name='for ' + str(each), amount=100) for i, each in enumerate(lines, 1)])
        invoice('SI-A', 'A', 'A', None)
        invoice('SI-ROW', None, 'A')
        invoice('SI-MIX', 'B', 'B', 'A')
        invoice('SI-B', 'B', 'B', '')
        invoice('SI-NONE', None, None, '')
        invoice('SI-HEAD', 'A', 'B')                    # the record names A, its only line B
        invoice('SI-DRAFT', 'A', 'A', docstatus=0)
        invoice('SI-GONE', 'A', 'A', docstatus=2)
        DB.put('Purchase Order Item', name='x', parent='SI-B', parenttype='Purchase Order', project='A')
        for name, project, kind in (('PE-A', 'A', 'Customer'), ('PE-PAY', 'A', 'Employee'), ('PE-B', 'B', 'Supplier'), ('PE-MOVE', 'A', '')):
            DB.put('Payment Entry', name=name, project=project, party_type=kind, party='P', docstatus=1, posting_date='2029-12-02', paid_amount=5)
        for i, about in enumerate(('SI-A', 'SI-B'), 1):
            DB.put('Payment Entry Reference', name=f'ref{i}', parent='PE-A', parenttype='Payment Entry', idx=i, reference_doctype='Sales Invoice', reference_name=about, allocated_amount=1)
        line = lambda name, voucher, number, project='A', party='', **more: DB.put('GL Entry', **{'name': name, 'posting_date': '2029-12-01', 'account': name, 'debit': 10, 'credit': 0,
                                                                                               'voucher_type': voucher, 'voucher_no': number, 'project': project, 'party_type': party, 'is_cancelled': 0, **more})
        line('g1', 'Sales Invoice', 'SI-A')
        line('g2', 'Sales Invoice', 'SI-B', 'B')
        line('g3', 'Sales Invoice', 'SI-NONE', None)
        line('g4', 'Payment Entry', 'PE-A', party='Customer', debit=0, credit=4)
        line('g5', 'Payment Entry', 'PE-PAY', party='Employee')
        line('g6', 'Payment Entry', 'PE-PAY')            # the bank's side of the same pay: it names nobody
        line('g7', 'Journal Entry', 'JV-1')              # wages typed by hand
        line('g8', 'Payroll Entry', 'PR-1')
        line('g9', 'Sales Invoice', 'SI-GONE', is_cancelled=1)
        self.name = self.let_in()
        self.during()


class Reading(Records):
    def names(self, doctype='Sales Invoice', **values):
        found = self.call('records', doctype=doctype, **values)
        names = [row['name'] for row in found['items']]
        self.assertEqual(found['total'], len(names), 'the count is of the same records')
        return sorted(names)

    def test_a_list_and_its_count_and_its_search(self):
        self.assertEqual(self.names(), ['SI-A', 'SI-GONE', 'SI-MIX', 'SI-ROW'])
        self.assertEqual(self.names(text='SI-B'), [])
        self.assertEqual(self.names(text='customer si-a'), ['SI-A'])
        self.assertEqual(self.names(text='%'), [], 'a sign, not everything')
        self.assertEqual(self.names(text="' OR 1=1 -- "), [])
        self.assertEqual(self.names(first='2030-01-01'), [])
        self.assertEqual(self.names('Payment Entry'), ['PE-A'], 'no pay, no other project, no transfer between own accounts')
        self.assertEqual(self.names('Purchase Order'), [])

    def test_one_record(self):
        seen = self.call('record', doctype='Sales Invoice', name='SI-A')
        self.assertEqual((seen['whole'], len(seen['lines']), seen['head']['grand_total'], seen['head']['project']), (True, 2, 200, 'A'))
        mixed = self.call('record', doctype='Sales Invoice', name='SI-MIX')
        self.assertEqual((mixed['whole'], [row['item_name'] for row in mixed['lines']], mixed['head']['project']), (False, ['for A'], None))
        for word in ('grand_total', 'net_total', 'outstanding_amount'):
            self.assertNotIn(word, mixed['head'], 'the sum would tell of the other project')
        self.assertNotIn('B', json.dumps(mixed['lines']))
        for hidden in ('SI-B', 'SI-NONE', 'SI-HEAD', 'SI-DRAFT', 'not there', '', None, ['SI-A'], '%'):
            self.refused('outside_closed', self.call, 'record', doctype='Sales Invoice', name=hidden)
        paid = self.call('record', doctype='Payment Entry', name='PE-A')
        self.assertEqual([row['reference_name'] for row in paid['lines']], ['SI-A'])
        self.assertEqual((paid['whole'], 'paid_amount' in paid['head']), (False, False), 'it pays a record of B too')
        self.assertNotIn('paid_amount', self.call('records', doctype='Payment Entry')['items'][0], 'a list shows no sums')
        self.refused('outside_closed', self.call, 'record', doctype='Payment Entry', name='PE-PAY')

    def test_every_kind_that_is_not_listed_is_closed(self):
        for name in [*kinds(), 'Salary Slip', 'Employee', 'User', 'File', 'Journal Entry', 'Bank Account', 'Expense Claim', 'GL Entry', 'nothing', None, ['Sales Invoice'],
                     'Sales Invoice` p; DROP TABLE x; --']:
            if name in list(self.rules.TYPES):
                continue
            self.refused('outside_closed', self.call, 'records', doctype=name)
            self.refused('outside_closed', self.call, 'record', doctype=name, name='x')
            self.refused('outside_closed', self.call, 'totals', doctype=name, by='party')

    def test_only_the_kinds_of_the_request(self):
        self.as_(HER)
        self.let_in(people=(LEELA,), kinds=('orders',), first='2030-01-06')
        self.during()
        self.door('/api/method/' + self.guards.API + 'records', user=LEELA)
        self.api.records('Sales Order')
        for work, values in ((self.api.records, {'doctype': 'Sales Invoice'}), (self.api.ledger, {}), (self.api.totals, {'doctype': 'Sales Invoice', 'by': 'party'}), (self.api.note_keep, {'text': 'x', 'doctype': 'GL Entry'})):
            self.refused('outside_closed', work, **values)

    def test_the_ledger(self):
        found = self.call('ledger')
        self.assertEqual([(row['account'], row['project']) for row in found['items']], [('g1', 'A')], 'PE-A pays an invoice of B too')
        self.assertEqual((found['debit'], found['credit']), (10, 0))
        self.refused('outside_closed', self.call, 'ledger', project='B')
        self.assertEqual(self.call('ledger', first='2030-01-01')['total'], 0)
        self.refused('days_wrong', self.call, 'ledger', first="2030' OR 1=1")
        DB.put('GL Entry', name='g1b', posting_date='2029-12-01', account='tax', debit=0, credit=10, voucher_type='Sales Invoice', voucher_no='SI-A', project='A', party_type='', is_cancelled=0)
        DB.commit()
        self.settings['outside_report_rows'] = 1
        self.refused('too_many_rows', self.call, 'ledger')

    def test_a_voucher_that_names_another_project_too_is_not_in_the_ledger(self):
        """The line of the party carries the record's project and the sum of everything in it (ERPNext, get_gl_dict)."""
        def voucher(kind, name, project, *lines, rows, party=''):
            DB.put(kind, name=name, project=project, docstatus=1, posting_date='2029-12-01', party_type=party)
            for i, each in enumerate(lines):
                DB.put(rows, name=f'{name}-{i}', parent=name, parenttype=kind, idx=i, project=each)
            DB.put('GL Entry', name=name, posting_date='2029-12-01', account=name, debit=1, credit=0, voucher_type=kind, voucher_no=name, project='A', party_type=party, is_cancelled=0)
        item = lambda name, project, *lines: voucher('Sales Invoice', name, project, *lines, rows='Sales Invoice Item')
        item('ok', 'A', 'A', None)
        item('mix-line', 'A', 'A', 'B')
        item('mix-none', None, 'A', None)
        item('mix-head', 'B', 'A')
        item('mix-tax', 'A', 'A')
        DB.put('Sales Taxes and Charges', name='tx', parent='mix-tax', parenttype='Sales Invoice', project='B')
        voucher('Stock Entry', 'ok-stock', 'A', 'A', rows='Stock Entry Detail')
        voucher('Stock Entry', 'mix-stock', 'A', 'A', 'B', rows='Stock Entry Detail')
        for name, *about in (('ok-pay', ('Sales Invoice', 'ok')), ('mix-pay', ('Sales Invoice', 'ok'), ('Sales Invoice', 'SI-B')), ('mix-pay-line', ('Sales Invoice', 'mix-line')), ('mix-pay-other', ('Journal Entry', 'JV-1'))):
            voucher('Payment Entry', name, 'A', rows='', party='Customer')
            for i, (kind, record) in enumerate(about):
                DB.put('Payment Entry Reference', name=f'{name}-{i}', parent=name, parenttype='Payment Entry', idx=i, reference_doctype=kind, reference_name=record)
        voucher('Payment Entry', 'mix-pay-cost', 'A', rows='', party='Supplier')
        DB.put('Payment Entry Deduction', name='dd', parent='mix-pay-cost', parenttype='Payment Entry', project='B')
        DB.commit()
        shown = {row['account'] for row in self.call('ledger')['items']}
        self.assertEqual(shown, {'g1', 'ok', 'ok-stock', 'ok-pay'})
        self.assertEqual({row['account'] for row in self.call('ledger', project='A')['items']}, shown)
        for name, kind in (('ok', 'Sales Invoice'), ('mix-line', 'Sales Invoice'), ('mix-none', 'Sales Invoice'), ('mix-head', 'Sales Invoice'), ('mix-tax', 'Sales Invoice'), ('ok-pay', 'Payment Entry'),
                           ('mix-pay', 'Payment Entry'), ('mix-pay-line', 'Payment Entry'), ('mix-pay-other', 'Payment Entry'), ('mix-pay-cost', 'Payment Entry')):
            self.assertEqual(self.call('record', doctype=kind, name=name)['whole'], name in shown, f'{name}: the record says the same')

    def test_a_voucher_of_two_projects_that_are_both_open_is_shown(self):
        self.as_(HER)
        self.let_in(people=(LEELA,), projects=('A', 'B'), kinds=('ledger',), first='2030-01-06')
        self.during()
        self.door('/api/method/' + self.guards.API + 'ledger', user=LEELA)
        shown = {row['account'] for row in self.api.ledger()['items']}
        self.assertEqual(shown, {'g1', 'g2', 'g4'}, 'the payment too: whether invoices are open does not count, only their projects')
        self.assertEqual({row['account'] for row in self.api.ledger(project='B')['items']}, {'g2'})

    def test_strange_values_are_a_refusal(self):
        for start in (float('inf'), float('nan'), 1e30, -1, 'x', [1]):
            self.refused('outside_closed', self.call, 'records', doctype='Sales Invoice', start=start)

    def test_a_list_is_sorted_by_named_fields_only(self):
        order = lambda **values: [row['name'] for row in self.call('records', doctype='Sales Invoice', **values)['items']]
        self.assertEqual(order(sort='name', down=False), ['SI-A', 'SI-GONE', 'SI-MIX', 'SI-ROW'])
        self.assertEqual(order(sort='party', down=True), ['SI-ROW', 'SI-MIX', 'SI-GONE', 'SI-A'])
        for wrong in ('grand_total', 'project', '1; --', None, ['name']):
            self.refused('outside_closed', self.call, 'records', doctype='Sales Invoice', sort=wrong)

    def test_totals_add_up_only_what_they_may_see_and_lead_to_its_records(self):
        DB.con.execute("UPDATE `tabSales Invoice` SET currency='INR', status='Paid', customer='C1'")
        DB.con.execute("UPDATE `tabSales Invoice` SET customer='C2', posting_date='2030-01-02' WHERE name='SI-ROW'")
        DB.commit()
        totals = lambda by, **values: [(row['value'], row['count'], row['amount']) for row in self.call('totals', doctype='Sales Invoice', by=by, **values)['items']]
        # SI-MIX counts with its one line of A, SI-GONE is cancelled, the rest of B and of no project is nowhere.
        self.assertEqual(totals('project'), [('A', 3, 400)])
        self.assertEqual(totals('party'), [('C1', 2, 300), ('C2', 1, 100)])
        self.assertEqual(totals('month'), [('2029-12', 2, 300), ('2030-01', 1, 100)])
        self.assertEqual(totals('status', first='2030-01-01'), [('Paid', 1, 100)])
        self.assertEqual(totals('party', text='SI-B'), [])
        for by, value, names in (('party', 'C1', ['SI-A', 'SI-MIX']), ('month', '2030-01', ['SI-ROW']), ('project', 'A', ['SI-A', 'SI-MIX', 'SI-ROW']), ('status', 'x', [])):
            self.assertEqual(self.names(only={'by': by, 'value': value}), names, by)
        for only in ({'by': 'project', 'value': 'B'}, {'by': 'grand_total', 'value': '1'}, {'by': 'party'}, 'party', ['party', 'C1'], {'by': 'party', 'value': ['C1']}):
            self.refused('outside_closed', self.call, 'records', doctype='Sales Invoice', only=only)
        self.assertEqual(self.names('Payment Entry', only={'by': 'project', 'value': 'A'}), ['PE-A'])
        for doctype, by in (('Payment Entry', 'party'), ('Sales Invoice', 'name'), ('Sales Invoice', None), ('Journal Entry', 'party'), ('GL Entry', 'party')):
            self.refused('outside_closed', self.call, 'totals', doctype=doctype, by=by)
        self.settings['outside_report_rows'] = 1
        self.refused('too_many_rows', self.call, 'totals', doctype='Sales Invoice', by='party')

    def test_nothing_gives_a_print_a_table_or_a_file(self):
        """Owner, 29 December 2026; it replaces the prints and exports of 28 December."""
        self.assertFalse(hasattr(self.api, 'take_out'))
        for name in ('take_out', 'export', 'print'):
            self.refused('outside_read_only', self.door, '/api/method/' + self.guards.API + name)
        for path in ('/api/method/frappe.utils.print_format.download_pdf', '/printview', '/private/files/a.png', '/api/method/frappe.desk.reportview.export_query', '/api/method/upload_file',
                     '/api/method/frappe.utils.file_manager.download_file'):
            for way in ('GET', 'POST'):
                with self.assertRaises(Denied, msg=path):
                    self.door(path, way)
        self.assertNotIn('takes_left', self.call('mine'))

    def test_whom_to_ask_and_when_to_leave(self):
        said = self.call('mine')
        self.assertEqual((said['ask'], said['idle']), (HER, 0))
        self.session['bound'] = 'office:k'
        self.assertEqual(self.call('mine')['idle'], 15)

    def test_their_first_address_leads_to_their_page(self):
        for path in ('/', '/place_holder'):
            with self.assertRaises(Leads) as caught:
                self.door(path, 'GET')
            self.assertEqual(caught.exception.args, ('/outside-read',))
            self.door(path, 'GET', HEAD)
        self.door('/outside-read', 'GET')
        self.refused('outside_read_only', self.door, '/outside-read', 'POST')
        self.assertEqual(LOGGED, [], 'and that is no fault of the door')
        CLOCK[0] = START + timedelta(days=30)
        self.refused('outside_ended', self.door, '/', 'GET')

    def test_what_was_opened_is_written_down_also_a_refused_try(self):
        self.call('record', doctype='Sales Invoice', name='SI-A')
        self.call('ledger')
        self.refused('outside_closed', self.call, 'record', doctype='Sales Invoice', name='SI-B')
        DB.commit()
        rows = DB.all('Outside Access Event', fields=['user', 'act', 'about', 'record', 'code'])
        self.assertEqual([(row.act, row.record, row.code) for row in rows], [('record', 'SI-A', None), ('ledger', None, None), ('refused', 'SI-B', 'outside_closed')])
        self.assertEqual({row.user for row in rows}, {MEENA})

    def test_monday(self):
        self.call('record', doctype='Sales Invoice', name='SI-A')
        self.call('ledger')
        CLOCK[0] = START + timedelta(days=30)
        self.as_('Administrator')       # as every job of the scheduler
        self.service.tick()
        lines = self.service.report_lines(START - timedelta(days=1), START + timedelta(days=40))
        self.assertEqual([(line[1], line[2].get('count'), line[2].get('approved'), line[2].get('opened'), 'taken' in line[2]) for line in lines],
                         [('line_outside_in', 1, ADMIN, None, False), ('line_outside_out', None, None, 2, False)])
        self.assertEqual(self.service.report_lines(START - timedelta(days=9), START - timedelta(days=2)), [])

    def test_every_field_named_here_is_one_of_the_kind(self):
        """Over the sources of the installed apps: no bank account, no mail address, no telephone number, nothing misspelt."""
        found = kinds()
        if 'Sales Invoice' not in found:
            self.skipTest('OUTSIDE_APPS is not set')
        for doctype, spec in {**self.rules.TYPES, 'GL Entry': {'head': self.rules.LEDGER, 'day': 'posting_date', 'whole': (), 'line': (), 'rows': None}}.items():
            fields = {field['fieldname']: field for field in found[doctype]['fields']}
            for name in (spec['day'], *spec['head'], *spec['whole'], 'project'):
                self.assertIn(name, fields, doctype)
                self.assertNotRegex(name, 'bank|iban|contact|mobile|email|phone|address|remarks')
            if spec['rows']:
                self.assertLessEqual({*spec['line'], 'project'} - {'idx'}, {field['fieldname'] for field in found[spec['rows']]['fields']}, doctype)


class Notes(Records):
    """Their own words: only they read them, they stay, and none tells of what they may not see."""

    def test_written_read_changed_and_deleted_by_its_person_alone(self):
        first = self.call('note_keep', text='  Ask for the contract.\nPage 2\x00 ', doctype='Sales Invoice', record='SI-A')['name']
        self.call('note_keep', text='March is missing', doctype='GL Entry')
        self.call('note_keep', text='Sort by date', doctype='Sales Invoice')
        kept = {row['name']: row for row in self.call('notes')['items']}
        self.assertEqual((len(kept), kept[first]['text'], kept[first]['record']), (3, 'Ask for the contract.\nPage 2', 'SI-A'))
        self.call('note_keep', name=first, text='Done')
        kept = DB.get_value('Outside Access Note', first, 'text')
        self.assertTrue(kept.startswith('locked:'), 'a right somebody adds, or a report on the table, shows no words')
        self.assertNotIn('Done', kept)
        self.assertEqual({row['name']: row['text'] for row in self.call('notes')['items']}[first], 'Done')
        DB.set_value('Outside Access Note', first, 'text', 'of another key')
        lost = {row['name']: row for row in self.call('notes')['items']}
        self.assertEqual((lost[first]['text'], lost[first]['unread']), ("This note can't be shown.", True))
        self.assertFalse(any('unread' in row for name, row in lost.items() if name != first))
        self.refused('note_unread', self.call, 'note_keep', name=first, text='written over')
        self.assertEqual(DB.get_value('Outside Access Note', first, 'text'), 'of another key', 'the old key may come back')
        self.as_(HER)
        self.let_in(people=(LEELA,), first='2030-01-06')
        self.during()
        with mock.patch.object(self, 'door', lambda path, real=self.door: real(path, user=LEELA)):
            self.assertEqual(self.call('notes')['items'], [])
            for values in ({'name': first, 'text': 'mine now'}, {'name': 'x', 'text': 'y'}, {'name': [first], 'text': 'y'}):
                self.refused('outside_closed', self.call, 'note_keep', **values)
            self.refused('outside_closed', self.call, 'note_drop', name=first)
        self.assertEqual(self.call('note_drop', name=first), {'name': first})
        self.assertEqual(len(self.call('notes')['items']), 2)
        for user in (HEAD, ADMIN):          # nobody of the company
            self.as_(user)
            FRAPPE.local.outside_reader = None
            self.refused('outside_closed', self.api.notes)

    def test_only_about_what_they_may_see(self):
        for values in ({'doctype': 'Sales Invoice', 'record': 'SI-B'}, {'doctype': 'Sales Invoice', 'record': 'not there'}, {'doctype': 'User'}, {'doctype': 'GL Entry', 'record': 'g2'}, {},
                       {'doctype': 'Salary Slip', 'record': 'x'}):
            self.refused('outside_closed', self.call, 'note_keep', text='x', **values)

    def test_the_length_and_the_number_have_an_end(self):
        for text, code in (('', 'note_empty'), (' \n ', 'note_empty'), (None, 'note_empty'), (['x'], 'note_empty'), ('x' * 2001, 'note_too_long')):
            self.refused(code, self.call, 'note_keep', text=text, doctype='GL Entry')
        with mock.patch.object(self.rules, 'MOST_NOTES', 2):
            for _ in range(2):
                name = self.call('note_keep', text='x' * 2000, doctype='GL Entry')['name']
            self.refused('too_many_notes', self.call, 'note_keep', text='x', doctype='GL Entry')
            self.call('note_keep', name=name, text='changing is always possible')
        self.assertTrue(any('FOR UPDATE' in query and 'Person' in query for query in DB.asked))

    def test_they_stay_after_the_end_and_come_back_with_a_new_access(self):
        self.call('note_keep', text='Kept', doctype='GL Entry')
        CLOCK[0] = START + timedelta(days=30)
        self.as_('Administrator')
        self.service.tick()
        self.let_in(first='2030-02-05', last='2030-02-10')
        CLOCK[0] = START + timedelta(days=33)
        self.session['created'] = int(CLOCK[0].timestamp())
        self.assertEqual([row['text'] for row in self.call('notes')['items']], ['Kept'])

    def test_no_role_has_a_right_on_them(self):
        self.assertEqual(OURS['Outside Access Note']['permissions'], [])


class Attachments(Records):
    def setUp(self):
        super().setUp()
        for name, about, url in (('f1', 'SI-A', '/private/files/a.png'), ('f2', 'SI-B', '/private/files/a.png'), ('f3', 'SI-MIX', '/private/files/a.png'),
                                 ('f4', 'SI-A', 'https://elsewhere.example/a.png'), ('f5', 'SI-A', '/private/files/a.xlsx'), ('f6', 'SI-A', '/private/files/a.pdf')):
            DB.put('File', name=name, attached_to_doctype='Sales Invoice', attached_to_name=about, is_folder=0, file_name=url.rsplit('/', 1)[1], file_url=url, file_size=10)
        DB.commit()

    def test_only_of_records_that_are_seen_as_a_whole(self):
        self.assertEqual([each['file'] for each in self.call('record', doctype='Sales Invoice', name='SI-A')['attachments']], ['f1', 'f6'])
        self.assertEqual(self.call('record', doctype='Sales Invoice', name='SI-MIX')['attachments'], [])
        self.assertNotIn('/files/', json.dumps(self.call('record', doctype='Sales Invoice', name='SI-A')))
        for name, file in (('SI-A', ['f1']), ('SI-A', {}), ('SI-A', 'f2'), ('SI-A', 'f4'), ('SI-A', 'f5'), ('SI-MIX', 'f3'), ('SI-B', 'f2'), ('SI-A', None)):
            self.refused('outside_closed', self.call, 'attachment', doctype='Sales Invoice', name=name, file=file)

    def test_whole_means_that_nothing_of_it_belongs_elsewhere(self):
        refers = lambda pay, *about: [DB.put('Payment Entry Reference', name=f'{pay}-{i}', parent=pay, parenttype='Payment Entry', idx=i, reference_doctype=kind, reference_name=name)
                                      for i, (kind, name) in enumerate(about, 1)]
        for name, *about in (('PE-1', ('Sales Invoice', 'SI-A')), ('PE-0',), ('PE-MIX', ('Sales Invoice', 'SI-A'), ('Sales Invoice', 'SI-MIX')),
                             ('PE-JV', ('Sales Invoice', 'SI-A'), ('Journal Entry', 'JV-1')), ('PE-DRAFT', ('Sales Invoice', 'SI-DRAFT')), ('PE-COST',)):
            DB.put('Payment Entry', name=name, project='A', party_type='Customer', docstatus=1, posting_date='2029-12-02', paid_amount=5)
            refers(name, *about)
        DB.put('Payment Entry Deduction', name='d', parent='PE-COST', parenttype='Payment Entry', project='B')
        DB.put('Payment Entry Deduction', name='d1', parent='PE-1', parenttype='Payment Entry', project='A')
        DB.put('Payment Entry Deduction', name='d2', parent='PE-1', parenttype='Payment Entry', project=None)
        for name, project in (('SI-TAX', 'A'), ('SI-ELSE', 'B')):       # a tax of B on an invoice of A; an invoice of B whose only line is of A
            DB.put('Sales Invoice', name=name, project=project, docstatus=1, posting_date='2029-12-01', grand_total=1)
            DB.put('Sales Invoice Item', name=name + '-1', parent=name, parenttype='Sales Invoice', idx=1, project='A')
        DB.put('Sales Taxes and Charges', name='t', parent='SI-TAX', parenttype='Sales Invoice', project='B')
        DB.put('Sales Taxes and Charges', name='t2', parent='SI-A', parenttype='Purchase Invoice', project='B')
        about = {'Payment Entry': ('PE-1', 'PE-0', 'PE-MIX', 'PE-JV', 'PE-DRAFT', 'PE-COST', 'PE-A'), 'Sales Invoice': ('SI-A', 'SI-ROW', 'SI-TAX', 'SI-ELSE', 'SI-MIX')}
        for doctype, names in about.items():
            for name in names:
                DB.put('File', name='F' + name, attached_to_doctype=doctype, attached_to_name=name, is_folder=0, file_name='a.png', file_url='/private/files/a.png', file_size=10)
        DB.commit()
        seen = {name: self.call('record', doctype=doctype, name=name) for doctype, names in about.items() for name in names}
        self.assertEqual({name for name, one in seen.items() if one['whole']}, {'PE-1', 'PE-0', 'SI-A', 'SI-ROW'})
        self.assertEqual({name for name, one in seen.items() if one['attachments']}, {'PE-1', 'PE-0', 'SI-A', 'SI-ROW'})
        self.assertNotIn('grand_total', seen['SI-TAX']['head'])
        self.assertEqual(seen['PE-1']['head']['paid_amount'], 5)
        self.refused('outside_closed', self.call, 'attachment', doctype='Payment Entry', name='PE-A', file='FPE-A')

    def test_a_page_is_a_picture_with_the_address_over_it(self):
        try:
            from PIL import Image, ImageChops
        except ImportError:
            self.skipTest('Pillow is not here')
        Image.new('RGB', (900, 500), 'white').save(FILES + '/a.png')
        found = self.call('attachment', doctype='Sales Invoice', name='SI-A', file='f1')
        self.assertTrue(found['picture'].startswith('data:image/jpeg;base64,'))
        data, count = self.pages.page(Path(FILES, 'a.png').read_bytes(), 0, MEENA)
        picture = Image.open(io.BytesIO(data))
        self.assertEqual((picture.format, picture.size, count), ('JPEG', (900, 500), 1))
        self.assertIsNotNone(ImageChops.invert(picture.convert('L')).point(lambda v: 255 if v > 20 else 0).getbbox(), 'the address is there')
        self.assertGreater(picture.convert('L').resize((1, 1)).getpixel((0, 0)), 200, 'and faint')
        for bad in (b'', b'<svg onload=x>', b'%PDF-1.4 broken', b'GIF89a'):
            with self.assertRaises(self.rules.Refused):
                self.pages.page(bad, 0, MEENA)
        with self.assertRaises(self.rules.Refused):
            self.pages.page(Path(FILES, 'a.png').read_bytes(), 1, MEENA)

    def test_a_pdf_page(self):
        try:
            import PIL  # noqa: F401
            import pypdfium2
        except ImportError:
            self.skipTest('pypdfium2 is not here')
        paper = pypdfium2.PdfDocument.new()
        paper.new_page(595, 842)
        paper.new_page(595, 842)
        paper.save(FILES + '/a.pdf')
        found = self.call('attachment', doctype='Sales Invoice', name='SI-A', file='f6', page=1)
        self.assertEqual(found['pages'], 2)
        self.refused('file_not_shown', self.call, 'attachment', doctype='Sales Invoice', name='SI-A', file='f6', page=2)

    def test_a_file_outside_the_folders_is_not_read(self):
        with self.assertRaises(self.rules.Refused):
            self.pages.read(FILES + '/../x', (FILES,))
        with self.assertRaises(self.rules.Refused):
            self.pages.read(FILES + '-other/x', (FILES,))
        with self.assertRaises(self.rules.Refused):
            self.pages.read(FILES + '/not-there.png', (FILES,))


class Ending(Base):
    def setUp(self):
        super().setUp()
        self.name = self.let_in()
        self.during()

    def test_by_itself(self):
        CLOCK[0] = START + timedelta(days=30)
        self.service.tick()
        self.assertEqual((DB.get_value('Outside Access', self.name, 'state'), DB.get_value('User', MEENA, 'enabled'), self.signin.people[MEENA]['active']), ('Ended', 0, False))
        self.assertIsNotNone(self.readers.reader(MEENA), 'it stays an outside account for good')
        self.assertFalse(self.readers.reader(MEENA)['runs'])

    def test_stopped_by_the_head_or_an_administrator_and_by_nobody_else(self):
        for user in (HER, 'other@x', MEENA):
            self.as_(user)
            with self.assertRaises(Refusal):
                self.api.stop(self.name)
        self.as_(ADMIN2)
        self.assertEqual(self.api.stop(self.name), {'code': 'done'})
        self.assertEqual(TOLD[-1][0], [HEAD])
        self.refused('outside_ended', self.door, '/api/method/' + self.guards.API + 'mine')

    def test_it_ends_also_when_what_it_names_is_gone(self):
        old = DB.get_value('Outside Access', self.name, 'department')
        self.addCleanup(GONE.clear)
        for gone in ({'A'}, {old}, {'A', old}):
            for how in ('stop', 'by itself'):
                with self.subTest(gone=gone, how=how):
                    GONE.clear()
                    self.setUp()
                    waits = self.ask(people=(LEELA,), first='2030-01-10')
                    DB.commit()
                    GONE.update(gone)
                    if how == 'stop':
                        self.as_(ADMIN2)
                        self.assertEqual(self.api.stop(self.name), {'code': 'done'})
                    else:
                        CLOCK[0] = START + timedelta(days=30)
                        self.as_('Administrator')
                        self.service.tick()
                        self.assertEqual(DB.get_value('Outside Access', waits, 'state'), 'Unanswered')
                    self.assertEqual((DB.get_value('Outside Access', self.name, 'state'), DB.get_value('Outside Access', self.name, 'close_waits'), DB.get_value('User', MEENA, 'enabled'),
                                      self.signin.people[MEENA]['active']), ('Stopped' if how == 'stop' else 'Ended', 0, 0, False))
                    self.refused('outside_ended', self.door, '/api/method/' + self.guards.API + 'mine')

    def test_a_yes_still_checks_what_it_names(self):
        waits = self.ask(people=(LEELA,), first='2030-01-10')
        self.addCleanup(GONE.clear)
        GONE.add('A')
        self.as_(HEAD)
        with self.assertRaises(Refusal):
            self.yes(waits)
        self.assertEqual(DB.get_value('Outside Access', waits, 'state'), 'Asked')

    def test_a_notice_that_fails_does_not_take_the_stop_back(self):
        self.as_(ADMIN2)
        with mock.patch.object(self.service, '_tell', side_effect=RuntimeError('the notices are broken')):
            self.assertEqual(self.api.stop(self.name), {'code': 'done'})
        self.assertEqual(DB.get_value('Outside Access', self.name, 'state'), 'Stopped')

    def test_stopped_here_also_when_the_signin_service_is_away(self):
        self.signin.away = True
        self.as_(HEAD)
        self.assertEqual(self.api.stop(self.name), {'code': 'signin_service_follows'})
        self.refused('outside_ended', self.door, '/api/method/' + self.guards.API + 'mine')
        self.signin.away = False
        self.as_('Administrator')
        self.service.tick()
        self.assertFalse(self.signin.people[MEENA]['active'])
        self.assertEqual(DB.get_value('Outside Access', self.name, 'close_waits'), 0)

    def test_a_second_access_begins_when_the_first_ends(self):
        CLOCK[0] = START + timedelta(days=5)
        second = self.let_in(first='2030-01-25', last='2030-01-30')
        self.assertEqual(self.signin.people[MEENA]['case'], self.name, 'the running one is not cut short')
        self.assertEqual(self.readers.reader(MEENA)['case'], self.name)
        CLOCK[0] = datetime(2030, 1, 21, 0, 1, tzinfo=timezone.utc)
        self.as_('Administrator')
        self.service.tick()
        self.assertEqual((self.signin.people[MEENA]['case'], DB.get_value('User', MEENA, 'enabled')), (second, 1))
        self.assertFalse(self.readers.reader(MEENA)['runs'])

    def night(self):
        CLOCK[0] = datetime(2030, 1, 21, 0, 1, tzinfo=timezone.utc)
        self.as_('Administrator')
        self.service.tick()

    def test_an_access_that_joins_keeps_the_passkey_and_one_after_a_gap_gets_a_link_by_itself(self):
        for first, keeps in (('2030-01-21', True), ('2030-01-25', False)):
            with self.subTest(first):
                self.setUp()
                self.signin.people[MEENA]['has_key'] = True
                self.service.tick()
                MAILS.clear()
                second = self.let_in(first=first, last='2030-01-30')
                self.service.tick()
                self.assertEqual((MAILS, DB.get_value('Outside Access Person', {'parent': second}, 'invited')), ([], None), 'nothing is said while the first one runs')
                self.night()
                self.assertEqual((self.signin.people[MEENA]['case'], self.signin.people[MEENA]['has_key'], len(MAILS)), (second, keeps, 0 if keeps else 1))
                self.service.tick()
                self.assertEqual((len(MAILS), DB.get_value('Outside Access Person', {'parent': second}, 'invited')), (0 if keeps else 1, 1), 'once')

    def test_after_a_stop_the_old_passkey_never_works_again(self):
        self.signin.people[MEENA]['has_key'] = True
        second = self.let_in(first='2030-01-21', last='2030-01-30')
        MAILS.clear()
        self.signin.no, self.signin.calls = MEENA, []
        self.as_(HEAD)
        self.api.stop(self.name)                    # the sign-in service is away
        self.as_('Administrator')
        self.service.compare()
        self.service.tick()
        self.assertNotIn('admit', [call[0] for call in self.signin.calls], 'the next access waits until the old key is gone')
        self.signin.no, self.signin.calls = None, []
        self.service.tick()
        done = [call[0] for call in self.signin.calls if call[0] in ('dismiss', 'admit', 'invite')]
        self.assertEqual((done, self.signin.people[MEENA]['case'], len(MAILS)), (['dismiss', 'admit'], second, 1))
        self.signin.people[MEENA]['has_key'] = True         # the new one, made with the new link
        DB.set_value('Outside Access', self.name, 'close_waits', 1)     # as when another person of the team failed
        self.service.tick()
        self.service.compare()
        self.assertTrue(self.signin.people[MEENA]['has_key'], 'a new key is not taken away')
        self.assertEqual(len(MAILS), 1)

    def test_after_a_stop_the_old_key_goes_whatever_period_the_signin_service_has(self):
        self.signin.people[MEENA].update(has_key=True, ends=self.signin.people[MEENA]['ends'] + 3600)        # changed there, before the hourly look
        second = self.let_in(first='2030-01-21', last='2030-01-30')
        self.as_(HEAD)
        self.api.stop(self.name)
        self.assertEqual((self.signin.people[MEENA]['case'], self.signin.people[MEENA]['has_key']), (second, False))

    def test_an_access_that_the_signin_service_never_got_and_that_was_stopped_ends_the_key_too(self):
        self.signin.people[MEENA]['has_key'] = True                     # the key of the first access
        joined = self.let_in(first='2030-01-21', last='2030-01-30')
        CLOCK[0] = datetime(2030, 1, 21, 9, tzinfo=timezone.utc)
        self.signin.no = MEENA                                          # away when the second one begins
        self.as_('Administrator')
        self.service.tick()
        self.as_(HEAD)
        self.assertEqual(self.api.stop(joined), {'code': 'signin_service_follows'})
        self.signin.no = None
        third = self.let_in(first='2030-01-21', last='2030-01-25')      # before the next minute
        self.assertEqual((self.signin.people[MEENA]['case'], self.signin.people[MEENA]['has_key']), (third, False))
        self.signin.people[MEENA]['has_key'] = True                     # the new one
        self.as_('Administrator')
        self.service.tick()
        self.service.compare()
        self.assertTrue(self.signin.people[MEENA]['has_key'], 'the waiting end of the stopped one does not take the new key')

    def test_a_new_access_after_a_stop_keeps_its_new_key(self):
        self.as_(HEAD)
        self.api.stop(self.name)
        self.let_in(first='2030-01-06', last='2030-01-30')
        self.signin.people[MEENA]['has_key'] = True
        self.signin.people[MEENA]['ends'] += 60
        self.service.compare()
        self.assertTrue(self.signin.people[MEENA]['has_key'])

    def test_a_mail_that_was_not_sent_is_sent_later(self):
        DB.set_value('Outside Access Person', DB.get_value('Outside Access Person', {'parent': self.name}), 'invited', 0)
        DB.commit()
        def fails(**_):
            DB.commit()                             # as a mail queue does that sends at once
            raise RuntimeError('no mail server')

        with mock.patch.object(FRAPPE, 'sendmail', side_effect=fails):
            self.service.invite(FRAPPE.get_doc('Outside Access', self.name))
        self.assertFalse(DB.get_value('Outside Access Person', {'parent': self.name}, 'invited'))
        self.service.invite(FRAPPE.get_doc('Outside Access', self.name))
        self.assertEqual((len(MAILS), DB.get_value('Outside Access Person', {'parent': self.name}, 'invited')), (1, 1))

    def test_a_later_access_that_is_stopped_leaves_the_running_one_alone(self):
        self.signin.people[MEENA]['has_key'] = True
        second = self.let_in(first='2030-01-21', last='2030-01-30')
        self.signin.calls = []
        self.as_(HEAD)
        self.api.stop(second)
        self.assertNotIn('dismiss', [call[0] for call in self.signin.calls])
        self.assertEqual((self.signin.people[MEENA]['case'], self.signin.people[MEENA]['has_key']), (self.name, True))

    def test_somebody_who_is_hired_is_released_by_an_administrator_when_nothing_is_open(self):
        self.as_(ADMIN)
        self.refused('address_reads_already', self.api.release, MEENA)
        self.api.stop(self.name)
        self.as_(HEAD)
        self.refused('administrator_only', self.api.release, MEENA)
        self.as_(ADMIN)
        self.refused('outside_closed', self.api.release, LEELA)
        self.api.release(MEENA)
        FRAPPE.local.outside_roles = None
        self.assertIsNone(self.readers.reader(MEENA))
        self.assertEqual((DB.get_value('User', MEENA, 'enabled'), FRAPPE.get_roles(MEENA)), (0, []))
        self.guards.employee(Doc(doctype='Employee', user_id=MEENA))

    def test_what_was_changed_at_the_signin_service_is_put_right(self):
        ends = self.signin.people[MEENA]['ends']
        self.signin.people[MEENA]['ends'] += 86400
        self.service.compare()
        self.assertEqual(self.signin.people[MEENA]['ends'], ends)
        CLOCK[0] = START + timedelta(days=30)
        self.as_('Administrator')
        self.service.tick()
        self.signin.people[MEENA]['active'] = True
        self.service.compare()
        self.assertFalse(self.signin.people[MEENA]['active'])
        self.assertEqual(self.signin.calls[-1], ('tidy',))

    def test_the_head_hears_three_days_before_once(self):
        TOLD.clear()
        CLOCK[0] = datetime(2030, 1, 16, 12, tzinfo=timezone.utc)
        self.service.soon()
        self.assertEqual(TOLD, [])
        CLOCK[0] = datetime(2030, 1, 17, 12, tzinfo=timezone.utc)
        self.service.soon()
        self.service.soon()
        self.assertEqual([people for people, _ in TOLD], [[HEAD]])

    def test_a_new_link_only_from_an_administrator(self):
        self.as_(HEAD)
        self.refused('administrator_only', self.api.invite_again, self.name, MEENA)
        self.as_(ADMIN)
        self.refused('outside_closed', self.api.invite_again, self.name, LEELA)
        self.api.invite_again(self.name, MEENA)
        self.assertEqual([call for call in self.signin.calls if call[0] == 'invite'][-1], ('invite', MEENA, 'laptop', True))
        self.assertIn(MEENA, self.ended)

    def nothing_counts(self):
        """The old browser is out for good, and so is a link that reached nobody."""
        self.assertIn(MEENA, self.ended)
        DB.rollback()
        row = self.browser._row({'user': MEENA})
        self.assertEqual((row['browser_key'], row['link'], row['code']), (None, None, None))

    def test_a_new_link_closes_the_old_browser_also_when_the_signin_service_is_away(self):
        self.service.invite(FRAPPE.get_doc('Outside Access', self.name))
        DB.set_value('Outside Access Browser', self.browser._row({'user': MEENA})['name'], 'browser_key', 'the lost laptop')
        DB.commit()
        self.signin.no = MEENA
        self.as_(ADMIN)
        self.refused('signin_service_unavailable', self.api.invite_again, self.name, MEENA)
        self.nothing_counts()

    def test_a_new_link_whose_mail_fails_brings_nothing_old_back(self):
        self.service.invite(FRAPPE.get_doc('Outside Access', self.name))
        DB.set_value('Outside Access Browser', self.browser._row({'user': MEENA})['name'], 'browser_key', 'the lost laptop')
        DB.commit()
        for commits in (True, False):
            def fails(**mail):
                DB.put('Email Queue', name=f'q{commits}', reference_doctype=mail['reference_doctype'], reference_name=mail['reference_name'], status='Not Sent', message=mail['message'])
                if commits:
                    DB.commit()
                raise RuntimeError('no mail server')
            self.as_(ADMIN)
            with mock.patch.object(FRAPPE, 'sendmail', side_effect=fails):
                self.refused('signin_service_unavailable', self.api.invite_again, self.name, MEENA)
            self.nothing_counts()
            self.assertEqual({(row['status'], row['message']) for row in DB.all('Email Queue', None, ['status', 'message'])}, {('Error', '')}, 'and it is not sent later')

    CODE = r'[A-HJ-KM-NP-Z2-9]{5}-[A-HJ-KM-NP-Z2-9]{5}'

    def mail(self, reads_on, people=(LEELA,)):
        """(what the phone was shown, the one mail) of an access that is let in."""
        self.as_('Administrator')
        self.service.tick()
        MAILS.clear()
        self.let_in(people=people, first='2030-01-10', reads_on=reads_on)
        self.as_('Administrator')
        self.service.tick()
        self.assertEqual(LOGGED, [], 'nobody is left without a link or a code')
        said, = MAILS
        return self.codes[-1].new_value, said['message']

    def test_the_head_chooses_where_they_read_and_the_mail_follows(self):
        for number, (choice, link, code) in enumerate((('Own laptop', True, False), ('Our computer', False, True), ('Both', True, True), (None, True, False))):
            who = f'p{number}@auditfirm.example'
            shown, mail = self.mail(choice, [who])
            self.assertIn('\n' + (choice or 'Own laptop') + '\n', shown, 'the key phone shows and signs it')
            self.assertEqual(('outside-start#' in mail, bool(re.search(self.CODE, mail))), (link, code))
            self.assertEqual(self.signin.people[who]['ways'], self.rules.READS_ON[choice or 'Own laptop'])
        for wrong in ('Home', ['Both'], 7):
            self.refused('places_missing', self.ask, reads_on=wrong, people=['new@auditfirm.example'], first='2030-01-10')

    def test_a_code_is_kept_as_a_hash_with_the_sites_secret(self):
        import hashlib
        code = re.search(self.CODE, self.mail('Our computer')[1]).group().replace('-', '')
        kept = str([dict(row) for row in DB.con.execute('SELECT * FROM `tabOutside Access Browser`')])
        self.assertIn(self.browser.code_hash(code), kept)
        self.assertNotIn(code, kept)
        self.assertNotIn(hashlib.sha256(code.encode()).hexdigest(), kept, 'ten signs could be tried out')

    def test_only_what_is_missing_is_sent(self):
        """The access that follows adds our computers: the laptop keeps its passkey and its browser, and only a code goes out."""
        self.as_('Administrator')
        self.service.tick()
        self.signin.people[MEENA]['has_key'] = True
        DB.set_value('Outside Access Browser', self.browser._row({'user': MEENA})['name'], 'browser_key', 'her laptop')
        name = self.let_in(people=[MEENA], first='2030-01-21', last='2030-01-25', reads_on='Both')
        MAILS.clear()
        CLOCK[0] = START + timedelta(days=20)
        self.signin.people[MEENA]['keys'] = ['laptop']
        real = self.signin.admit
        self.signin.admit = lambda *args: (real(*args), self.signin.people[MEENA].update(keys=['laptop']))
        self.as_('Administrator')
        self.service.tick()
        self.service.tick()
        self.assertEqual(LOGGED, [])
        said, = MAILS
        self.assertEqual((said['reference_name'], 'outside-start' in said['message'], bool(re.search(self.CODE, said['message']))), (name, False, True))
        self.assertEqual(self.browser._row({'user': MEENA})['browser_key'], 'her laptop')

    def test_the_hourly_look_sends_no_link_and_tells_the_administrators(self):
        DB.set_value('Outside Access Person', DB.get_value('Outside Access Person', {'parent': self.name}), 'invited', 1)
        self.signin.people[MEENA].update(active=False, has_key=False)       # switched off there by hand
        MAILS.clear()
        self.as_('Administrator')
        self.service.compare()
        self.service.tick()
        self.assertEqual((MAILS, self.signin.people[MEENA]['active'], self.alerts), ([], True, ['outside-signin-changed']))
        self.service.compare()
        self.assertEqual(len(self.alerts), 1, 'nothing differs any more')


class Words(Base):
    def test_every_text_can_be_filled_in(self):
        """Also one with a place named like the function's own parameter: the mail with the {code} was never sent for that reason."""
        for name, words in self.texts.TEXTS.items():
            places = set(re.findall(r'{(\w+)}', words))
            said = self.texts.text(name, **{place: 'x' for place in places})
            self.assertNotIn('{', said, name)


class Hooks(unittest.TestCase):
    def test_the_guide_names_every_code_call_and_setting(self):
        guide = (ROOT / 'docs/guides/outside-access.md').read_text(encoding='utf-8')
        here = ROOT / 'erpnext_drive_integrations'
        code = ''.join(p.read_text(encoding='utf-8') for p in [*(here / 'outside_access').glob('*.py'), here / 'custom_hr/account_names.py'])
        said = set(re.findall(r"(?:_refuse|_refused|refuse|refused|Refused|_no|_deny|deny|AuthenticationError|_once|_words)\(\s*'([a-z]+(?:_[a-z]+)+)'", code))
        said |= {name for name in re.findall(r"'((?:outside|signin_service|too_many|no_more|file)_[a-z_]+)'", code) if name not in ('outside_access', 'outside_roles', 'outside_reader', 'outside_unread', 'outside_release', 'outside_maybe', 'outside_told', 'file_name', 'file_url', 'file_size')}
        self.assertGreater(len(said), 25)
        self.assertEqual(sorted(name for name in said if f'`{name}`' not in guide), [])
        words = (here / 'outside_access/texts.py').read_text(encoding='utf-8')
        self.assertEqual(sorted(name for name in said if f"'{name}': " not in words and name not in SETTINGS), [], 'nobody reads a code')
        calls = re.findall(r'^def ([a-z]\w*)', (here / 'outside_access/api.py').read_text(encoding='utf-8'), re.M)
        self.assertEqual([name for name in calls if f'`{name}`' not in guide], [])

    def test_the_door_is_always_loaded_and_the_last_check_of_who_is_calling(self):
        import ast
        source = (ROOT / APP / 'hooks.py').read_text(encoding='utf-8')
        self.assertIn('"owner", "outside_access"):', source)
        tree, scope = ast.parse(source), {'_OFF_UNLESS_ON': ()}
        exec(ast.unparse(next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_feature_enabled')), scope)  # noqa: S102 - our own code
        self.assertTrue(scope['_feature_enabled']('outside_access', {'outside_access': False}), 'no switch turns it off')
        self.assertFalse(scope['_feature_enabled']('drive_store', {'drive_store': False}))
        body = next(n for n in ast.parse((ROOT / APP / 'custom_hr/administrators.py').read_text(encoding='utf-8')).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'check_request').body
        self.assertEqual([ast.unparse(n) for n in body[1:3]], ['from erpnext_drive_integrations.outside_access import door', 'door.request()'], 'before anything can return')
        door = (ROOT / APP / 'outside_access/door.py').read_text(encoding='utf-8')
        self.assertEqual([ast.unparse(n) for n in ast.parse(door).body if isinstance(n, (ast.Import, ast.ImportFrom))], ['import frappe'], 'it works when the others do not')
        hooks = (ROOT / APP / 'outside_access/hooks.py').read_text(encoding='utf-8')
        self.assertNotIn('outside_access.guards.', hooks)
        self.assertEqual(set(re.findall(r"G \+ '(\w+)'", hooks)), set(re.findall(r'^def ([a-z]\w*)', door, re.M)) - {'request', 'may_be_outside', 'no_shares'})
        owner = (ROOT / APP / 'custom_hr/owner_hooks.py').read_text(encoding='utf-8')
        self.assertIn('A + "check_request"]\n', owner[owner.index('auth_hooks = ['):])
        always = source[source.index('_ALWAYS = {'):source.index('for _feature in')]
        self.assertGreater(always.index('"owner":'), max(always.index(f'"{each}":') for each in ('presence', 'api_keys', 'personal')), 'after what signs somebody in')


if __name__ == '__main__':
    unittest.main()
