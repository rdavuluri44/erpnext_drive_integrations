"""The list of outside websites since 26 December 2026 (P374, P397; CONTRACT.md, section 16): the never list, the
guidelines, the calls of the page and of the person at the Desk, the log, the alerts, the record types that refuse every
other way of writing, and the ticks' one step for the sites listed before. Frappe is a small fake; the module's own code
and the record types' own classes are imported for real. The page runs in a browser when Playwright and Chrome are here.
Written with AI assistance (Claude)."""
import copy
import importlib
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = 'erpnext_drive_integrations'
SITES, ROW, REQUEST, LOG = 'Thin Client Web Sites', 'Thin Client Web Site', 'Thin Client Web Request', 'Thin Client Web Log'
from erpnext_drive_integrations.thinclient_sessions import web_sites as W  # noqa: E402

YES = {'work': True, 'personal': False, 'send_out': False}


def site(name='Tax', address='tax.example', **more):
    return {'id': '', 'name': name, 'address': address, 'media': False, 'upload': False, 'download': False,
            'addresses': [], **more}


class NeverList(unittest.TestCase):
    def test_the_file(self):
        found = W.never_list()
        self.assertEqual(tuple(found), W.GROUPS)
        for group, hosts in found.items():
            self.assertGreater(len(hosts), 20, group)
            self.assertEqual(list(hosts), sorted(hosts), group)
            for host in hosts:
                self.assertFalse([o for o in hosts if o != host and W._under(host, o)], f'{host} is covered already')

    def test_known_services_and_everything_below_them(self):
        for host in ('mail.google.com', 'gmail.com', 'outlook.live.com', 'rediffmail.com', 'mail.zoho.in', 'mail.yahoo.com',
                     'wetransfer.com', 'eu.wetransfer.com', 'we.tl', 'drive.google.com', 'www.dropbox.com', 'mega.nz',
                     'onedrive.live.com', 'www.terabox.com', 'digiboxx.com', 'web.whatsapp.com', 'www.facebook.com',
                     'sharechat.com', 'arattai.in', 'x.com'):
            self.assertTrue(W.never(host), host)

    def test_what_work_needs_is_not_on_it(self):
        for host in ('google.com', 'www.google.com', 'accounts.google.com', 'maps.google.com', 'microsoft.com',
                     'login.microsoftonline.com', 'login.live.com', 'outlook.office.com', 'zoom.us', 'zoom.com', 'zoho.com',
                     'accounts.zoho.in', 'mail.gov.in', 'email.gov.in', 'incometax.gov.in', 'www.gst.gov.in',
                     'ewaybillgst.gov.in', 'yahoo.com', 'notdropbox.com', 'dropbox.com.example.org', 'netflix.com',
                     'inbox.com.example', 'fbx.com', 'example.com'):
            self.assertFalse(W.never(host), host)

    def test_no_site_named_in_the_repository_is_on_it(self):
        """Every `hosts` list and site address in the thin client's guides, examples and tests."""
        named = set()
        for folder, pattern in (('docs', '*.md'), ('integrations/thinclient', '*.*'), ('deployment', '*.json')):
            for path in (ROOT / folder).rglob(pattern):
                if path.suffix not in ('.md', '.json', '.py') or not path.is_file():
                    continue
                text = path.read_text(encoding='utf-8')
                for found in re.findall(r'"(?:hosts|url)"\s*:\s*(\[[^\]]*\]|"[^"]*")', text):
                    named |= {h.lower() for h in re.findall(r'(?:[a-z0-9-]+\.)+[a-z]{2,}', found, re.I)}
        self.assertGreater(len(named), 3)
        self.assertEqual({h for h in named if W.host_ok(h) and (W.never(h) or W.public_suffix(h))}, set())

    def test_a_list_that_is_not_in_its_form_stops_us(self):
        good = {'version': 1, 'hosts': {g: ['a.example'] for g in W.GROUPS}}
        W.read_never(json.dumps(good))
        for change in ({'version': 2}, {'hosts': {}}, {'more': 1}, {'hosts': {**good['hosts'], 'mail': ['A.example']}},
                       {'hosts': {**good['hosts'], 'mail': ['a.example', 'a.example']}},
                       {'hosts': {**good['hosts'], 'mail': 'a.example'}}):
            with self.assertRaises(ValueError, msg=change):
                W.read_never(json.dumps({**good, **change}))

    def test_no_spelling_gets_around_it(self):
        for text in ('GMAIL.com', 'gmail.com.', 'https://Gmail.com/', 'https://gmail.com./x', ' gmail.com ', 'a.b.gmail.com',
                     'FACEBOO\u212a.com'):
            self.assertTrue(W.never(W.parse_host(text)), text)
        for text in ('gmail.com:443', 'https://gmail.com:8443', 'https://tax.example@gmail.com', 'https://gmail.com@tax.example',
                     'https://tax.example\\@gmail.com', 'gmail.com..', 'http://gmail.com', '2130706433', '127.1', '0x7f.1',
                     '0x7f000001', '0177.0.0.1', '1.2.3.4', '[::1]', 'https://[::ffff:1.2.3.4]/', '1.2.3.0x4', 'gm\u0430il.com',
                     '\uff47mail.com', 'xn--gmail-.com', 'gmail.com%2e', 'gmail%2ecom', 'gmail.com\x00', 'https://tax.example:99999', 5,
                     None, ['gmail.com']):
            with self.assertRaises(W.Invalid, msg=repr(text)):
                W.parse_host(text)

    def test_it_wins_over_a_listed_parent(self):
        rows = W.clean([site('Search', 'google.com')])
        self.assertTrue(W.allowed('www.google.com', rows))
        self.assertFalse(W.allowed('drive.google.com', rows))

    def test_an_address_that_came_on_it_later_leaves_every_list_but_stops_no_save(self):
        sites = [site('Old', 'gmail.com'), site('Tax', 'tax.example', addresses=['cdn.dropbox.com', 'cdn.example'])]
        for bad in ([sites[0]], [sites[1]]):
            with self.assertRaises(W.Invalid) as got:
                W.clean(bad)
            self.assertEqual((got.exception.code, str(got.exception)), ('never', W.TEXT_NEVER))
        rows = W.clean(sites, had={'gmail.com', 'cdn.dropbox.com'})
        self.assertEqual([(s['id'], s['hosts']) for s in W.listing(rows)], [('tax', ['tax.example', 'cdn.example'])])
        self.assertNotIn('dropbox', json.dumps(W.signed(rows)))


    def test_a_line_end_is_no_part_of_a_host(self):
        for host in ('gmail.com\n', 'tax.example\n'):
            self.assertFalse(W.host_ok(host))
        self.assertEqual(W.merge_blocked({}, [{'site': 'tax', 'host': 'cdn.example\n', 'count': 1}], W.clean([site(id='tax')]), 1), [])
        self.assertEqual(W.clean([site(id='tax\n')])[0]['id'], 'tax')

    def test_a_never_address_beneath_its_listed_parent_is_refused_and_not_dropped(self):
        with self.assertRaises(W.Invalid) as got:
            W.clean([site('Search', 'google.com', addresses=['drive.google.com'])])
        self.assertEqual((got.exception.code, got.exception.text), ('never', 'drive.google.com'))
        self.assertEqual(W.clean([site('Search', 'google.com', addresses=['www.google.com'])])[0]['addresses'], [])


class PublicSuffixes(unittest.TestCase):
    def test_both_sections_wildcards_exceptions_and_letters(self):
        for host in ('co.in', 'gov.in', 'nic.in', 'co.uk', 'github.io', 'pages.dev', 'web.app', 'azurewebsites.net',
                     's3.amazonaws.com', 'cloudfront.net', 'kawasaki.jp', 'any.kawasaki.jp', 'any.ck',
                     'xn--55qx5d.cn'):
            self.assertTrue(W.public_suffix(host), host)
        for host in ('tax.example', 'incometax.gov.in', 'example.co.in', 'example.github.io', 'google.com', 'zoom.us',
                     'city.kawasaki.jp', 'www.ck', 'a.b.kawasaki.jp', 'x.any.ck'):
            self.assertFalse(W.public_suffix(host), host)

    def test_the_pinned_file(self):
        text = W.SUFFIX_FILE.read_text(encoding='utf-8')
        self.assertIn('https://mozilla.org/MPL/2.0/', text)
        self.assertIn('===BEGIN ICANN DOMAINS===', text)
        self.assertIn('===BEGIN PRIVATE DOMAINS===', text)
        version = re.search(r'^// VERSION: (\S+)$', text, re.M).group(1)
        [listed] = [p for p in json.loads((ROOT / 'docs/open-source.json').read_text(encoding='utf-8'))['projects']
                    if p['name'] == 'Public Suffix List']
        self.assertTrue(listed['licence'].startswith('MPL-2.0'))
        self.assertIn(version, listed['note'])
        self.assertIn(W.SUFFIX_SHA256, listed['note'])
        self.assertIn(version, (ROOT / APP / 'thinclient_sessions/web_sites.py').read_text(encoding='utf-8'))

    def test_another_file_stops_us(self):
        self.addCleanup(W.suffix_rules.cache_clear)
        W.suffix_rules.cache_clear()
        with mock.patch.object(W, 'SUFFIX_SHA256', '0' * 64), self.assertRaises(ValueError):
            W.public_suffix('co.in')

    def test_refused_as_a_site_and_beneath_one_but_one_in_force_stays(self):
        for bad in (site('All', 'co.in'), site('All', 'https://GitHub.io./'), site(addresses=['co.uk'])):
            with self.assertRaises(W.Invalid) as got:
                W.clean([bad])
            self.assertEqual(got.exception.code, 'not_address')
        rows = W.from_signed({'sites': [{'id': 'all', 'name': 'All', 'url': 'https://co.in/', 'hosts': ['co.in', 'github.io']}]})
        self.assertEqual(W.listing(rows)[0]['hosts'], ['co.in', 'github.io'])


class Signed(unittest.TestCase):
    def test_a_list_in_force_is_taken_whole_or_not_at_all(self):
        good = {'id': 'a', 'name': 'A', 'url': 'https://a.example/', 'hosts': ['a.example']}
        for bad in ({**good, 'id': 'b', 'url': 'https://b.example:8443/'}, {**good, 'id': 'b', 'url': 'https://b.example/{x'},
                    {**good, 'hosts': []}, 'b'):
            with self.assertRaises(W.Invalid, msg=bad):
                W.from_signed({'sites': [good, bad]})
        with self.assertRaises(W.Invalid):
            W.from_signed({'ok': True})
        self.assertEqual(W.from_signed({'sites': []}), [])
        self.assertEqual(len(W.from_signed({'sites': [good, {**good, 'id': 'b'}]})), 2, 'the same address twice, from before')

    def test_the_same_own_address_twice_is_refused(self):
        twice = [site(id='tax'), site('Other', 'https://tax.example/login', id='other')]
        with self.assertRaises(W.Invalid):
            W.clean(twice)
        self.assertEqual(len(W.clean(twice, had_own=['tax.example'] * 2)), 2, 'from before')
        with self.assertRaises(W.Invalid):
            W.clean([*twice, site('Third', id='third')], had_own=['tax.example'] * 2)

    def test_the_two_file_lists_are_always_sent_also_empty(self):
        """A thin client reads a missing list as "every site has it": so none may ever be missing."""
        for sites in ([], [site()], [site(upload=True)], [site(download=True)]):
            body = W.signed(W.clean(sites))
            self.assertEqual(set(body), {'sites', 'media_sites', 'upload_sites', 'download_sites'})
            self.assertEqual(body['upload_sites'], ['tax'] if sites and sites[0]['upload'] else [])
            self.assertEqual(body['download_sites'], ['tax'] if sites and sites[0]['download'] else [])
            self.assertIsInstance(body['upload_sites'], list)

    def test_a_list_in_force_is_read_as_a_thin_client_reads_it(self):
        listed = {'sites': [{'id': 'a', 'name': 'A', 'url': 'https://a.example/', 'hosts': ['a.example']},
                            {'id': 'b', 'name': 'B', 'url': 'https://b.example/', 'hosts': ['b.example']}], 'media_sites': []}
        ticks = lambda got: [(r['upload'], r['download']) for r in W.from_signed(got)]
        self.assertEqual(ticks(listed), [(True, True)] * 2, 'from before the ticks')
        self.assertEqual(ticks({**listed, 'upload_sites': [], 'download_sites': ['b']}), [(False, False), (False, True)])

    def test_the_limits(self):
        many = [site(f'S{i}', f's{i}.example') for i in range(100)]
        self.assertEqual(len(W.clean(many, W.limits(1))), 100)
        for sites, most in ((many[:21], W.limits(0)), (many + [site()], W.limits(1))):
            with self.assertRaises(W.Invalid):
                W.clean(sites, most)
        full = [site(f'S{i}', f's{i}.example', addresses=[f'h{i}-{n}.example' for n in range(19)]) for i in range(21)]
        self.assertEqual(len(W.clean(full[:20], W.limits(1))), 20)      # 400 addresses
        with self.assertRaises(W.Invalid):
            W.clean(full, W.limits(1))

    def test_a_given_id_stays_with_its_site(self):
        rows = W.clean([site('Tax'), site('Tax', 'other.example', id='tax')])
        self.assertEqual([(r['id'], r['host']) for r in rows], [('tax-2', 'tax.example'), ('tax', 'other.example')])


class Guidelines(unittest.TestCase):
    def test_every_answer(self):
        for work in (True, False):
            for personal in (True, False):
                for out in (True, False):
                    for upload in (True, False):
                        want = ([] if work else ['not_work']) + (['personal_send_out'] if personal and (out or upload) else [])
                        self.assertEqual(W.broken({'work': work, 'personal': personal, 'send_out': out}, upload), want)

    def test_an_answer_is_yes_or_no(self):
        self.assertEqual([W.yes(v) for v in (True, 1, '1', 'true', False, 0, '0', 'false', None, '', 'maybe', 2, [])],
                         [True] * 4 + [False] * 4 + [None] * 5)
        self.assertIsNone(W.answers({'work': 1, 'personal': 0}))

    def test_a_reason_reads_as_it_was_written(self):
        self.assertEqual(W.reason('For\x00 the\u202e order\u2066\x1b[1m\n now\u200f'), 'For the order[1m now')
        self.assertEqual(W.reason('\u202e\u200e\x07 '), '')
        for text in ('\u0915\u094d\u200d\u0937', '\u0d28\u0d4d\u200c'):      # joiners that Indian scripts need
            self.assertEqual(W.reason(text), text)

    def test_settings(self):
        self.assertEqual(W.settings({}), {'asks_per_day': 20, 'log_days': 365})
        self.assertEqual(W.settings({'asks_per_day': '5', 'log_days': 29}), {'asks_per_day': 5, 'log_days': 365})


# ---------- a small Frappe ----------

class Denied(Exception):
    pass


class TooMany(Exception):
    pass


def CLOCK():
    return FAKE.now


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class Document(Row):
    """Enough of Frappe's Document: a save runs the record type's own `validate` first."""

    def __init__(self, data):
        super().__init__(copy.deepcopy(data))
        object.__setattr__(self, 'flags', Row())

    def __setattr__(self, key, value):
        self[key] = value

    def __deepcopy__(self, memo):
        return copy.deepcopy(dict(self), memo)

    def set(self, key, value):
        self[key] = value

    def append(self, key, value):
        self.setdefault(key, []).append(Row(value))

    def is_new(self):
        return self.name not in FAKE.tables.get(self.doctype, {})

    def insert(self):
        self.name = self.name or f'r{len(FAKE.tables[self.doctype]) + 1}'
        self.validate()
        FAKE.tables[self.doctype][self.name] = copy.deepcopy(dict(self))
        return self

    def save(self):
        self.validate()
        if self.doctype == SITES:
            FAKE.single = copy.deepcopy(dict(self))
        else:
            FAKE.tables[self.doctype][self.name] = copy.deepcopy(dict(self))
        return self


def match(row, filters):
    ops = {'>': lambda a, b: a is not None and a > b, '<': lambda a, b: a is not None and a < b, 'in': lambda a, b: a in b}
    return all(ops[want[0]](row.get(k), want[1]) if isinstance(want, list) else row.get(k) == want
               for k, want in filters.items())


class Fake:
    """The site: records, who is signed in, the publisher's answers."""

    def __init__(self):
        self.tables = {REQUEST: {}, LOG: {}}
        self.single = {'doctype': SITES, 'name': SITES, 'seeded': 1, 'ticks': 'set', 'sites': [], 'addresses': []}
        self.user, self.conf, self.errors, self.alerts, self.seen = 'admin@example.com', {}, [], {}, []
        self.calls, self.now = {}, 1_798_300_000.0
        self.committed = self.state()
        self.publisher, self.sent, self.alerts_fail = (200, {'ok': True}), [], False
        self.listed = (200, {'ok': True, 'sites': [], 'media_sites': []})

    def state(self):
        return copy.deepcopy((self.tables, self.single, getattr(self, 'alerts', {})))

    def rollback(self, save_point=None):
        if save_point is None:
            self.tables, self.single, self.alerts = copy.deepcopy(self.committed)


FAKE = Fake()


def make_frappe():
    frappe = types.ModuleType('frappe')
    frappe.whitelist = lambda **kw: (lambda fn: fn)
    frappe.PermissionError = Denied

    def throw(message, exc=ValueError):
        raise exc(message)
    frappe.throw = throw
    frappe.session = type('Session', (), {'user': property(lambda s: FAKE.user)})()
    frappe.local = types.SimpleNamespace(response={})
    frappe.form_dict = {}
    frappe.conf = types.SimpleNamespace(get=lambda k, d=None: FAKE.conf.get(k, d))
    frappe.get_roles = lambda user: ['System Manager'] if user.startswith('admin') else ['Employee']
    frappe.log_error = lambda *a, **k: FAKE.errors.append(a)
    classes = {}

    def cls(doctype):
        if doctype not in classes:
            slug = doctype.lower().replace(' ', '_')
            module = importlib.import_module(f'{APP}.cloud_integrations.doctype.{slug}.{slug}')
            classes[doctype] = getattr(module, doctype.replace(' ', ''))
        return classes[doctype]

    def get_doc(doctype, name=None):
        if isinstance(doctype, dict):
            return cls(doctype['doctype'])(doctype)
        return cls(doctype)(FAKE.tables[doctype][name])

    def get_single(doctype):
        doc = cls(doctype)(FAKE.single)
        for table in ('sites', 'addresses'):
            doc[table] = [Row(r) for r in doc.get(table) or []]
        return doc

    def get_all(doctype, filters=None, fields=None, order_by=None, limit=None, pluck=None):
        rows = [dict(r) for r in FAKE.tables[doctype].values() if match(r, filters or {})]
        if order_by:
            rows.sort(key=lambda r: str(r.get(order_by.split()[0])))
        return [r[pluck] if pluck else {f: r.get(f) for f in fields} for r in rows[:limit or None]]
    frappe.get_doc, frappe.get_single, frappe.get_all = get_doc, get_single, get_all

    def delete(doctype, filters):
        FAKE.tables[doctype] = {n: r for n, r in FAKE.tables[doctype].items() if not match(r, filters)}

    def commit():
        FAKE.committed = FAKE.state()
    frappe.db = types.SimpleNamespace(
        exists=lambda doctype, filters: bool(get_all(doctype, filters, ['name'])),
        count=lambda doctype, filters: len(get_all(doctype, filters, ['name'])),
        set_single_value=lambda doctype, field, value, **k: FAKE.single.update({field: value}),
        get_single_value=lambda doctype, field: FAKE.single.get(field),
        commit=commit, rollback=lambda save_point=None: FAKE.rollback(save_point), savepoint=lambda name: None, delete=delete)
    model, document = types.ModuleType('frappe.model'), types.ModuleType('frappe.model.document')
    document.Document, model.document, frappe.model = Document, document, model
    utils = types.ModuleType('frappe.utils')
    utils.get_url = lambda: 'https://erp.example.com'
    utils.get_fullname = lambda user: {'ravi@example.com': 'Ravi', 'admin@example.com': 'Priya'}.get(user, user)
    utils.get_system_timezone = lambda: 'UTC'
    frappe.utils = utils
    limiter = types.ModuleType('frappe.rate_limiter')

    def rate_limit(limit, seconds, methods=None, ip_based=True, user_based=False):
        def decorate(fn):
            def wrapper(*args, **kwargs):
                key = (fn.__name__, FAKE.user if user_based else '', int(CLOCK() // seconds))
                FAKE.calls[key] = FAKE.calls.get(key, 0) + 1
                if FAKE.calls[key] > limit:
                    raise TooMany()
                return fn(*args, **kwargs)
            return wrapper
        return decorate
    limiter.rate_limit = rate_limit
    alerts = types.ModuleType(f'{APP}.admin_alerts.api')

    def upsert(source, line):
        if FAKE.alerts_fail:
            raise RuntimeError('no inbox')
        if line['state'] == 'resolved' and line['key'] not in FAKE.alerts:
            return {'ok': True, 'name': None}
        FAKE.alerts[line['key']] = line
        return {'ok': True, 'name': line['key']}
    alerts.upsert, alerts.mark_seen = upsert, lambda names, user: FAKE.seen.append((names, user))
    return {'frappe': frappe, 'frappe.model': model, 'frappe.model.document': document, 'frappe.utils': utils,
            'frappe.rate_limiter': limiter, alerts.__name__: alerts}


class Site(unittest.TestCase):
    """Each test has its own fake Frappe, and the modules that import it are put back afterwards."""

    def setUp(self):
        global FAKE
        FAKE = Fake()
        kept = {n: m for n, m in sys.modules.items() if n.startswith((APP + '.thinclient_sessions', APP + '.cloud_integrations',
                                                                      APP + '.admin_alerts'))}
        for name in kept:
            if not name.endswith('.web_sites') and name != APP + '.thinclient_sessions':
                del sys.modules[name]
        patch = mock.patch.dict(sys.modules, make_frappe())
        patch.start()

        def restore():
            for name in [n for n in sys.modules if n.startswith(APP + '.')]:
                if name in kept or name.startswith((APP + '.thinclient_sessions', APP + '.cloud_integrations')):
                    del sys.modules[name]
            patch.stop()
            sys.modules.update(kept)
        self.addCleanup(restore)
        sys.modules[APP + '.thinclient_sessions.web_sites'] = W
        importlib.import_module(APP + '.admin_alerts').api = sys.modules[APP + '.admin_alerts.api']
        self.api = importlib.import_module(APP + '.thinclient_sessions.web_sites_api')
        self.api.sessions.clock = lambda: self.now
        self.now = 1_798_300_000.0
        FAKE.conf['cloud_thinclient_settings_publisher'] = {'url': 'http://100.64.0.10:8088', 'token': 'x' * 40}

        def call(method, path, body=None, opener=None):
            if method == 'GET':
                return FAKE.listed
            FAKE.sent.append(body)
            return FAKE.publisher
        self.api._call = call

    def save(self, *sites, version=None):
        return self.api.save(json.dumps(list(sites)), version or self.api.get()['version'])

    def listed(self):
        return {s['id']: s for s in self.api.get()['sites']}

    def add(self, **more):
        got = self.save(*self.api.get()['sites'], site(**{**YES, **more}))
        self.assertTrue(got['ok'], got)

    def as_user(self, user, fn, *a, **k):
        FAKE.user, before = user, FAKE.user
        try:
            return fn(*a, **k)
        finally:
            FAKE.user = before

    def ask(self, host='shop.example', reason='For the order', user='ravi@example.com'):
        return self.as_user(user, self.api.ask, host, reason)

    def request(self, **k):
        self.assertEqual(self.ask(**k), {'ok': True, 'state': 'sent'})
        return self.api.requests()['requests'][-1]['id']

    def actions(self):
        return [r['action'] for r in FAKE.tables[LOG].values()]


class Page(Site):
    def test_only_administrators(self):
        for fn in (self.api.get, self.api.save, self.api.ignore, self.api.requests, self.api.decide):
            for user in ('ravi@example.com', 'Guest'):
                with self.assertRaises(Denied):
                    self.as_user(user, fn)

    def test_a_new_site_needs_the_questions_and_starts_without_file_ticks(self):
        got = self.save(site())
        self.assertEqual((got['ok'], got['error'], got['index']), (False, 'needs_answers', 0))
        self.assertEqual((FAKE.single['sites'], FAKE.sent), ([], []))
        self.add()
        self.assertEqual([(s['upload'], s['download']) for s in self.api.sites()['sites']], [(False, False)])
        self.assertEqual((FAKE.sent[-1]['upload_sites'], FAKE.sent[-1]['download_sites']), ([], []))

    def test_what_goes_to_the_publisher_always_has_both_lists(self):
        self.add()
        self.save(*[{**s, 'download': True} for s in self.api.get()['sites']])
        self.save()
        self.api.publish_if_behind()
        self.assertEqual([(b['upload_sites'], b['download_sites']) for b in FAKE.sent], [([], []), ([], ['tax']), ([], [])])

    def test_against_a_guideline_only_with_a_reason_and_the_others_see_it(self):
        bad = site(work=False, personal=True, send_out=True)
        got = self.save(bad)
        self.assertEqual((got['error'], got['broken']), ('needs_why', ['not_work', 'personal_send_out']))
        self.assertEqual(self.save({**bad, 'why': '  '})['error'], 'needs_why')
        self.assertTrue(self.save({**bad, 'why': 'The bank asks for it'})['ok'])
        [(key, line)] = FAKE.alerts.items()
        self.assertIn('The bank asks for it', line['detail'])
        self.assertIn(W.TEXT_GUIDELINE['not_work'], line['detail'])
        self.assertLessEqual(len(line['title']), 140)
        self.assertEqual(FAKE.seen, [([key], 'admin@example.com')], 'unread for the others, not for the one who did it')
        self.assertIn('against_guideline', self.actions())

    def test_the_inbox_that_fails_stops_an_approval_against_a_guideline(self):
        FAKE.alerts_fail = True
        with self.assertRaises(RuntimeError):
            self.save(site(work=False, personal=False, send_out=False, why='Needed'))
        self.assertEqual(FAKE.sent, [])

    def test_the_upload_tick_later_is_judged_again(self):
        self.add(personal=True)
        got = self.save({**self.listed()['tax'], 'upload': True})
        self.assertEqual((got['error'], got['broken']), ('needs_why', ['personal_send_out']))
        # another answer now does not get around the one given before
        self.assertEqual(self.save({**self.listed()['tax'], 'upload': True, **YES})['error'], 'needs_why')
        self.assertTrue(self.save({**self.listed()['tax'], 'upload': True, 'why': 'Tender papers'})['ok'])
        self.assertEqual(self.api.sites()['sites'][0]['upload'], True)

    def test_a_site_from_before_keeps_its_ticks_and_is_asked_when_it_gets_one_back(self):
        FAKE.single['sites'] = [{'site_id': 'old', 'site_name': 'Old', 'url': 'https://old.example/', 'upload': 1, 'download': 1}]
        self.assertTrue(self.save(self.listed()['old'])['ok'])
        self.assertTrue(self.save({**self.listed()['old'], 'upload': False})['ok'])
        self.assertEqual(self.save({**self.listed()['old'], 'upload': True})['error'], 'needs_answers')

    def test_another_address_under_a_known_id_is_a_new_site(self):
        self.add()
        self.assertEqual(self.save({**self.listed()['tax'], 'address': 'other.example'})['error'], 'needs_answers')

    def test_a_never_address_and_our_own_are_refused_everywhere(self):
        self.add()
        for bad in ([site('Mail', 'mail.google.com', **YES)], [{**self.listed()['tax'], 'addresses': ['www.dropbox.com']}]):
            got = self.save(*bad)
            self.assertEqual((got['error'], got['message']), ('never', W.TEXT_NEVER))
        for own in ('erp.example.com', 'example.com', 'x.erp.example.com'):
            self.assertEqual(self.save(site('Own', own, **YES))['message'], f'This is not a web address: {own}.')

    def test_an_older_page_does_not_undo_a_decision(self):
        old = self.api.get()
        self.add()
        got = self.api.save(old['sites'], old['version'])
        self.assertEqual((got['error'], got['message']), ('changed', W.TEXT_NOT_SAVED))
        self.assertEqual(self.api.save([])['error'], 'changed', 'no version at all')
        self.assertIn('tax', self.listed())

    def test_nothing_is_kept_when_the_publisher_does_not_take_it(self):
        self.request()
        FAKE.committed = FAKE.state()
        for answer in ((0, {}), (400, {'code': 'bad_request'}), (500, {})):
            FAKE.publisher, FAKE.sent = answer, []
            got = self.save(site('Shop', 'shop.example', **YES))
            self.assertEqual((got['error'], got['message']), ('not_saved', W.TEXT_NOT_SAVED))
            self.assertEqual(len(FAKE.sent), 1, 'never sent again without the two lists')
            self.assertEqual((FAKE.single['sites'], self.actions(), len(self.api.requests()['requests'])), ([], ['asked'], 1))

    def test_a_save_whose_end_is_not_known_is_put_right_by_the_hourly_job(self):
        self.add()
        kept, FAKE.committed = FAKE.sent[-1], FAKE.state()
        for answer, again in (((400, {}), 0), ((0, {}), 1), ((502, {}), 1), ((200, {}), 1)):
            FAKE.publisher = answer
            self.assertEqual(self.save(self.listed()['tax'], site('Shop', 'shop.example', **YES))['error'], 'not_saved')
            FAKE.rollback()                       # what the request has not committed is gone
            self.assertEqual(list(self.listed()), ['tax'])
            FAKE.publisher, FAKE.sent = (200, {'ok': True}), []
            self.api.publish_if_behind()
            self.assertEqual(FAKE.sent, [kept] * again, answer)
            FAKE.committed = FAKE.state()

    def in_force(self, *sites):
        FAKE.single.update(seeded='0', ticks='')
        FAKE.committed = FAKE.state()
        FAKE.listed = (200, {'ok': True, 'media_sites': [], 'sites': [
            {'id': f's{n}', 'name': f'S{n}', 'url': url, 'hosts': [url.split('/')[2].split(':')[0]]} for n, url in enumerate(sites)]})

    def test_a_list_in_force_that_is_refused_is_never_replaced(self):
        for bad in ('https://b.example:8443/', 'https://b.example/{x'):
            self.in_force('https://a.example/', bad)
            before = FAKE.single
            page, says = self.api.get(), f'This is not a web address: {bad}.'
            self.assertEqual((page['sites'], page['message']), ([], says))
            self.api.publish_if_behind()
            got = self.save(site(**YES))
            self.assertEqual((got['error'], got['message']), ('not_saved', says))
            self.assertEqual((FAKE.single, FAKE.sent), (before, []))
            [line] = FAKE.committed[2].values()
            self.assertEqual((line['state'], line['title']), ('open', 'Websites: list_in_force_refused'))
            self.assertIn('b.example', line['detail'])
        self.in_force('https://a.example/')
        self.assertEqual(len(self.api.get()['sites']), 1)
        self.assertEqual([a['state'] for a in FAKE.alerts.values()], ['resolved'])

    REFUSED = (400, {'ok': False, 'code': 'refused', 'message': 'the thin-client settings have problems:'})

    def test_an_address_of_ours_only_the_publisher_knows_is_named(self):
        self.add()
        FAKE.committed, FAKE.publisher = FAKE.state(), self.REFUSED
        got = self.save(self.listed()['tax'], site('Bank', 'bank.example', **YES), site('Files', 'files.example.com', **YES))
        self.assertEqual((got['error'], got['message']), ('not_address', 'This is not a web address: files.example.com.'))
        self.assertEqual(list(self.listed()), ['tax'])
        self.assertEqual(self.save(self.listed()['tax'], site('Bank', 'bank.example', **YES))['message'], W.TEXT_NOT_SAVED,
                         'not known which: no address is blamed')
        FAKE.publisher = (400, {'code': 'refused', 'message': "web.sites[1].hosts: bank.example is the Desk's own domain"})
        self.assertEqual(self.save(self.listed()['tax'], site('Bank', 'bank.example', **YES))['message'],
                         'This is not a web address: bank.example.')

    def test_a_stored_site_the_publisher_refuses_later_is_named(self):
        self.add(address='files.example.com')
        FAKE.single['published'], FAKE.publisher = '', self.REFUSED
        self.api.publish_if_behind()
        [line] = FAKE.alerts.values()
        self.assertEqual((line['state'], line['title'], line['detail']), ('open', 'Websites: list_refused', 'files.example.com'))
        FAKE.publisher = (200, {'ok': True})
        self.api.publish_if_behind()
        self.assertEqual([a['state'] for a in FAKE.alerts.values()], ['resolved'])

    def test_a_stored_address_from_before_is_named_at_the_next_save(self):
        self.add()
        FAKE.single['sites'][0]['url'] = 'https://tax.example/a?x=1'
        got = self.save(*self.api.get()['sites'], site('Bank', 'bank.example', **YES))
        self.assertEqual((got['error'], got['message']), ('not_address', 'This is not a web address: https://tax.example/a?x=1.'))
        self.assertTrue(self.save()['ok'], 'it can be removed')

    def test_our_own_domain(self):
        for host, domain in (('erp.example.com', 'example.com'), ('example.com', 'example.com'), ('a.b.example.co.in', 'example.co.in'),
                             ('me.github.io', 'me.github.io')):
            self.assertEqual(W.own_domain(host), domain)

    def test_a_pasted_address_still_gives_its_host(self):
        self.assertEqual(self.ask("https://shop.example/a'b?x=1#y"), {'ok': True, 'state': 'sent'})

    def test_a_list_in_force_that_cannot_be_read_now_is_not_wiped(self):
        self.in_force('https://a.example/')
        FAKE.listed = (0, {})
        self.assertEqual(self.save(site(**YES))['error'], 'not_saved')
        rid = self.request()
        self.assertEqual(self.api.decide(rid, True, **YES)['error'], 'not_saved')
        self.assertEqual((FAKE.single['sites'], FAKE.sent), ([], []))

    def test_a_public_suffix(self):
        got = self.save(site('All', 'co.in', **YES))
        self.assertEqual((got['error'], got['message']), ('not_address', 'This is not a web address: co.in.'))
        self.assertEqual(self.ask('gov.in'), {'ok': False, 'error': 'not_address'})
        rid = self.request()
        FAKE.tables[REQUEST][rid]['host'] = 'github.io'         # asked before this rule
        self.assertEqual(self.api.decide(rid, True, **YES)['error'], 'not_address')
        self.assertEqual(FAKE.sent, [])

    def test_a_public_suffix_in_force_stays_and_the_administrators_are_told(self):
        self.in_force('https://co.in/')
        page = self.api.get()
        self.assertEqual(self.api.sites()['sites'][0]['hosts'], ['co.in'])
        [line] = FAKE.alerts.values()
        self.assertEqual((line['state'], line['title'], line['detail']), ('open', 'Websites: public_suffix co.in', 'S0'))
        FAKE.alerts.clear()
        self.api.purge()
        self.assertEqual(len(FAKE.alerts), 1, 'told again while it stands there')
        self.assertTrue(self.save(*page['sites'])['ok'])
        self.assertTrue(self.save()['ok'])
        self.assertEqual([a['state'] for a in FAKE.alerts.values()], ['resolved'])

    def test_removing_a_site_and_adding_it_again_keeps_the_answers(self):
        self.add(personal=True)
        self.assertEqual(self.save(self.listed()['tax'], site('Second', upload=True, **YES))['error'], 'not_saved')
        again = site('Again', upload=True, **YES)
        got = self.save(again)                                  # another id in one save
        self.assertEqual((got['error'], got['broken']), ('needs_why', ['personal_send_out']))
        self.assertTrue(self.save()['ok'])
        self.assertEqual(self.save(site('Again', upload=True))['error'], 'needs_answers')
        got = self.save(again)                                  # and after it was gone
        self.assertEqual((got['error'], got['broken']), ('needs_why', ['personal_send_out']))
        rid = self.request(host='tax.example')
        self.assertEqual(self.api.decide(rid, True, upload=True, **YES)['error'], 'needs_why')
        self.assertTrue(self.save({**again, 'why': 'Tender'})['ok'])
        self.assertEqual(FAKE.single['sites'][0]['personal'], 1)

    def test_a_report_before_the_step_for_the_ticks_does_not_use_it_up(self):
        FAKE.single.update(ticks='', sites=[{'site_id': 'old', 'site_name': 'Old', 'url': 'https://old.example/'}])
        with mock.patch.object(self.api, '_body', lambda: {'ticket': 't', 'items': [{'site': 'old', 'host': 'cdn.example', 'count': 1}]}), \
                mock.patch.object(self.api.rules, 'read_ticket', lambda *a: {'p': 'work'}), \
                mock.patch.object(self.api.sessions, '_key', lambda: 'k'), \
                mock.patch.object(self.api.sessions, 'settings', lambda: {'ticket_max_hours': 1}):
            self.assertEqual(self.api.blocked(), {'ok': True, 'new': 1})
        self.assertEqual(FAKE.single['ticks'], '')
        self.in_force('https://a.example/')
        FAKE.single['sites'] = []
        self.api.get()
        self.assertEqual(FAKE.single['ticks'], 'set')

    def test_the_largest_list_can_be_read_back(self):
        """GET /sites is cut at READ_MAX, and a cut answer is none at all."""
        host = lambda n: f'{n:04d}' + '.'.join(['h' * 59, 'h' * 63, 'h' * 63, 'h' * 61])
        sites = [site(chr(0x20000 + n) * 40, f'https://{host(n * 4)}/' + 'p' * 200, id='i' * 29 + f'{n:03d}', media=True, upload=True,
                      download=True, addresses=[host(n * 4 + k) for k in (1, 2, 3)]) for n in range(W.NEW_LIMITS[0])]
        with mock.patch.object(W, 'parse_address', lambda text: (text, text.removeprefix('https://').split('/')[0])):
            rows = W.clean(sites, W.NEW_LIMITS)                 # longer than what may be typed (300), so nothing is larger
        body = W.signed(rows)
        self.assertEqual((sum(len(s['hosts']) for s in body['sites']), {len(h) for s in body['sites'] for h in s['hosts']}),
                         (W.NEW_LIMITS[1], {253}))
        self.assertLessEqual(len(json.dumps({'ok': True, **body}).encode()), self.api.READ_MAX)
        self.assertGreater(len(json.dumps({'ok': True, **body}).encode()), 200 * 1024, 'the largest one')

    def test_the_log_says_what_changed(self):
        self.add(download=True)
        self.save({**self.listed()['tax'], 'name': 'Taxes', 'media': True, 'download': False, 'addresses': ['cdn.example']})
        self.save()
        self.assertEqual(self.actions(), ['site_added', 'download_on', 'site_changed', 'media_on', 'download_off', 'address_added',
                                          'site_removed', 'answers'])
        self.assertEqual({r['user'] for r in FAKE.tables[LOG].values()}, {'admin@example.com'})

    def test_the_list_in_force_is_read_once_and_kept(self):
        FAKE.single.update(seeded='0', ticks='')
        FAKE.listed = (200, {'ok': True, 'media_sites': [], 'sites': [
            {'id': 'a', 'name': 'A', 'url': 'https://a.example/', 'hosts': ['a.example']}]})
        page = self.api.get()
        self.assertEqual([(s['upload'], s['download']) for s in page['sites']], [(True, True)])
        self.assertEqual(FAKE.committed[1]['seeded'], '1')
        self.assertTrue(self.api.save(page['sites'], page['version'])['ok'], 'no questions for what was listed')

    def test_the_hourly_job_sends_only_what_the_publisher_lacks(self):
        self.add()
        count = len(FAKE.sent)
        self.api.publish_if_behind()
        self.assertEqual(len(FAKE.sent), count)
        FAKE.single['published'] = ''
        FAKE.publisher = (400, {'code': 'bad_request'})
        self.api.publish_if_behind()
        FAKE.publisher = (200, {'ok': True})
        self.api.publish_if_behind()
        self.api.publish_if_behind()
        self.assertEqual(len(FAKE.sent), count + 2)

    def test_a_never_host_is_not_offered_as_blocked(self):
        rows = W.clean([site(id='tax')])
        self.assertEqual(W.merge_blocked({}, [{'site': 'tax', 'host': h, 'count': 1} for h in ('www.facebook.com', 'cdn.example')],
                                         rows, 1), [('tax', 'cdn.example')])


class People(Site):
    def test_guests_get_nothing(self):
        for fn in (self.api.sites, self.api.ask, self.api.answers, self.api.seen, self.api.record):
            with self.assertRaises(Denied):
                self.as_user('Guest', fn)

    def test_sites_always_says_true_or_false(self):
        self.add(download=True)
        [got] = self.as_user('ravi@example.com', self.api.sites)['sites']
        self.assertEqual(got, {'id': 'tax', 'name': 'Tax', 'url': 'https://tax.example/', 'hosts': ['tax.example'],
                               'media': False, 'upload': False, 'download': True})
        FAKE.single['sites'][0].update(upload=None, media='')
        [got] = self.api.sites()['sites']
        self.assertIs(got['upload'], False)
        self.assertIs(got['media'], False)

    def test_ask_every_state(self):
        self.add()
        self.assertEqual(self.ask('10.0.0.1'), {'ok': False, 'error': 'not_address'})
        self.assertEqual(self.ask('www.dropbox.com', ''), {'ok': True, 'state': 'never'})
        self.assertEqual(self.ask('www.tax.example', ''), {'ok': True, 'state': 'allowed'})
        for bad in ('', '  ', None, 'x' * 301, 5):
            self.assertEqual(self.ask(reason=bad), {'ok': False, 'error': 'no_reason'})
        self.assertEqual(FAKE.tables[REQUEST], {}, 'what was only tried is not kept')
        self.assertEqual(self.ask(), {'ok': True, 'state': 'sent'})
        self.assertEqual(self.ask('SHOP.example.'), {'ok': True, 'state': 'waiting'})
        [line] = FAKE.alerts.values()
        self.assertEqual((line['title'], line['detail'], line['link']),
                         ('Ravi asks for shop.example.', 'Reason: For the order', '/thin-client-web-sites'))

    def test_too_many(self):
        FAKE.single['asks_per_day'] = 2
        self.ask('a.example'), self.ask('b.example')
        self.assertEqual(self.ask('c.example'), {'ok': False, 'error': 'too_many'})
        self.assertEqual(self.ask('c.example', user='ann@example.com')['state'], 'sent')
        self.now += 86401
        self.assertEqual(self.ask('c.example')['state'], 'sent')

    def test_approved(self):
        rid = self.request()
        self.request(user='ann@example.com')
        self.assertEqual(self.api.decide(rid, True)['error'], 'needs_answers')
        self.assertEqual(self.api.decide(rid, True, name='Shop', download='1', **YES), {'ok': True})
        self.assertEqual(self.api.requests(), {'requests': []})
        for user in ('ravi@example.com', 'ann@example.com'):
            [answer] = self.as_user(user, self.api.answers)['answers']
            self.assertEqual((answer['host'], answer['state'], answer['reason']), ('shop.example', 'approved', ''))
        self.assertEqual(self.api.decide(rid, True, **YES), {'ok': False, 'error': 'decided'})
        [got] = self.api.sites()['sites']
        self.assertEqual((got['name'], got['upload'], got['download']), ('Shop', False, True))
        self.assertEqual([a['state'] for a in FAKE.alerts.values()], ['resolved'])

    def test_refused_needs_a_reason_and_only_the_person_reads_it(self):
        rid = self.request()
        self.assertEqual(self.api.decide(rid, False), {'ok': False, 'error': 'no_reason'})
        self.assertEqual(self.api.decide(rid, 'maybe', why='x'), {'ok': False, 'error': 'bad_request'})
        self.assertEqual(self.api.decide(rid, '0', why='Use Drive'), {'ok': True})
        [answer] = self.as_user('ravi@example.com', self.api.answers)['answers']
        self.assertEqual((answer['state'], answer['reason']), ('refused', 'Use Drive'))
        self.assertEqual(self.as_user('ann@example.com', self.api.answers), {'answers': []})
        self.assertEqual(self.as_user('ann@example.com', self.api.seen, rid), {'ok': False, 'error': 'not_found'})
        self.assertEqual(self.as_user('ravi@example.com', self.api.seen, rid), {'ok': True})
        self.assertEqual(self.as_user('ravi@example.com', self.api.answers), {'answers': []})
        self.assertEqual(self.actions(), ['asked', 'refused', 'seen'])

    def test_decide_against_a_guideline_and_a_host_that_came_on_the_never_list(self):
        rid = self.request()
        got = self.api.decide(rid, True, work=True, personal=True, send_out=False, upload=True)
        self.assertEqual((got['error'], got['broken']), ('needs_why', ['personal_send_out']))
        self.assertTrue(self.api.decide(rid, True, work=True, personal=True, send_out=False, upload=True, why='Tender')['ok'])
        rid = self.request(host='files.example')
        with mock.patch.object(W, 'never_list', lambda: {'mail': ('files.example',)}):
            self.assertEqual(self.api.decide(rid, True, **YES)['error'], 'never')

    def test_an_own_request_is_decided_and_logged_as_that(self):
        rid = self.request(user='admin@example.com')
        self.assertTrue(self.api.decide(rid, True, **YES)['ok'])
        self.assertTrue([r for r in FAKE.tables[LOG].values() if 'their own request' in r['detail']])

    def test_a_site_added_on_the_page_answers_whoever_waits(self):
        self.request(host='www.tax.example')
        self.add()
        self.assertEqual(self.as_user('ravi@example.com', self.api.answers)['answers'][0]['state'], 'approved')

    def test_record(self):
        self.add(download=True)
        sha = 'a' * 64
        self.assertEqual(self.api.record('tax', 'down', 'C:\\x\\Plan.pdf', '12', sha), {'ok': True})
        self.assertEqual(self.api.record('tax', 'up', 'Plan.pdf', 12), {'ok': False, 'error': 'not_allowed'})
        self.assertEqual(self.api.record('gone', 'down', 'Plan.pdf', 12), {'ok': False, 'error': 'not_found'})
        for bad in (('tax', 'side', 'a', 1), ('tax', 'down', '', 1), ('tax', 'down', 'a', -1), ('tax', 'down', 'a', 'x'),
                    ('tax', 'down', 'a', 1, 'zz'), ('tax', ['up'], 'a', 1)):
            self.assertEqual(self.api.record(*bad), {'ok': False, 'error': 'bad_request'}, bad)
        lines = [r for r in FAKE.tables[LOG].values() if r.get('file_name')]
        self.assertEqual([(r['action'], r['file_name'], r['size'], r['sha256']) for r in lines],
                         [('down', 'Plan.pdf', '12', sha), ('up_not_allowed', 'Plan.pdf', '12', '')],
                         'nothing for a site that does not exist')

    def test_record_has_a_limit_for_each_person(self):
        self.add(download=True)
        with mock.patch.object(self.api, 'RECORDS_PER_HOUR', 600):
            for _ in range(600):
                self.api.record('gone', 'down', 'a', 1)
            with self.assertRaises(TooMany):
                self.api.record('tax', 'down', 'a', 1)
            self.assertEqual(self.as_user('ravi@example.com', self.api.record, 'tax', 'down', 'a', 1), {'ok': True})
            FAKE.now += 3600
            self.assertEqual(self.api.record('tax', 'down', 'a', 1), {'ok': True})

    def test_the_log_is_kept_for_its_days(self):
        rid = self.request()
        self.api.decide(rid, False, why='No')
        self.request(host='b.example')
        self.now += 366 * 86400
        self.api.purge()
        self.assertEqual(FAKE.tables[LOG], {})
        self.assertEqual([r['state'] for r in FAKE.tables[REQUEST].values()], ['Waiting'])


class OtherWays(Site):
    """A form, an import or the API: only the settings of the list can be changed, and nothing of the rest."""

    def setUp(self):
        super().setUp()
        self.add()
        self.frappe = sys.modules['frappe']

    def test_the_list(self):
        def tried(change):
            doc = self.frappe.get_single(SITES)
            change(doc)
            return doc
        for change in (lambda d: d.append('sites', {'site_id': 'x', 'site_name': 'X', 'url': 'https://gmail.com/'}),
                       lambda d: d.append('addresses', {'site_id': 'tax', 'host': 'gmail.com', 'state': 'Address'}),
                       lambda d: d['sites'][0].update(upload=1), lambda d: d['sites'][0].update(url='https://x.example/'),
                       lambda d: d['sites'][0].update(personal=1), lambda d: d.set('sites', []), lambda d: d.set('ticks', ''),
                       lambda d: d.set('seeded', 0), lambda d: d.set('published', 'x')):
            with self.assertRaises(Denied):
                tried(change).save()
        forged = tried(lambda d: d['sites'][0].update(upload=1))
        forged.flags.web_checked = True
        with self.assertRaises(Denied):
            forged.save()
        tried(lambda d: d.update(asks_per_day=5, log_days='', all_thin_clients_new=1)).save()
        self.assertEqual(FAKE.single['asks_per_day'], 5)
        for key, value in (('asks_per_day', 201), ('asks_per_day', 'x'), ('log_days', 29)):
            with self.assertRaisesRegex(ValueError, 'web_setting_out_of_range'):
                tried(lambda d: d.set(key, value)).save()

    def test_the_longer_list_keeps_its_switch(self):
        FAKE.single.update(all_thin_clients_new=1)
        self.save(self.listed()['tax'], *[site(f'S{i}', f's{i}.example', **YES) for i in range(20)])
        doc = self.frappe.get_single(SITES)
        doc.set('all_thin_clients_new', 0)
        with self.assertRaisesRegex(ValueError, 'web_list_too_long'):
            doc.save()

    def test_requests_and_the_log(self):
        rid = self.request()
        for doctype in (REQUEST, LOG):
            with self.assertRaises(Denied):
                self.frappe.get_doc({'doctype': doctype}).insert()
        name = next(iter(FAKE.tables[LOG]))
        for doctype, name in ((REQUEST, rid), (LOG, name)):
            doc = self.frappe.get_doc(doctype, name)
            with self.assertRaises(Denied):
                doc.save()
            with self.assertRaises(Denied):
                doc.on_trash()
        with self.assertRaises(Denied):
            self.api._write(self.frappe.get_doc(LOG, name))      # not even our own code changes a line

    def test_the_record_types(self):
        folder = ROOT / APP / 'cloud_integrations/doctype'
        for doctype in (REQUEST, LOG):
            slug = doctype.lower().replace(' ', '_')
            data = json.loads((folder / slug / f'{slug}.json').read_text(encoding='utf-8'))
            self.assertEqual(data['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1, 'export': 1}])
            self.assertEqual((data['track_changes'], data['field_order']), (1, [f['fieldname'] for f in data['fields']]))
        single = json.loads((folder / 'thin_client_web_sites/thin_client_web_sites.json').read_text(encoding='utf-8'))
        fields = {f['fieldname']: f for f in single['fields']}
        self.assertEqual(set(single['field_order']), set(fields))
        for key, (default, low, high) in W.SETTINGS.items():
            self.assertEqual((fields[key]['default'], fields[key]['description']), (str(default), f'{low} to {high}'))
        rows = json.loads((folder / 'thin_client_web_site/thin_client_web_site.json').read_text(encoding='utf-8'))
        ticks = {f['fieldname']: f.get('default') for f in rows['fields']}
        self.assertEqual((ticks['upload'], ticks['download']), ('0', '0'))


class OneStep(unittest.TestCase):
    def test_sites_listed_before_keep_both_and_it_runs_once(self):
        rows, single = {'a': {}, 'b': {}, 'new': {'answered': 1}}, {'seeded': 1}
        frappe = types.ModuleType('frappe')
        frappe.get_all = lambda doctype, filters, pluck: [n for n, r in rows.items() if r.get('answered', 0) == filters['answered']]
        frappe.db = types.SimpleNamespace(get_single_value=lambda d, f: single.get(f),
                                          set_value=lambda d, name, values, **k: rows[name].update(values),
                                          set_single_value=lambda d, f, v: single.update({f: v}))
        name = APP + '.thinclient_sessions.patches.web_ticks'
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            sys.modules.pop(name, None)
            step = importlib.import_module(name)
            step.execute()
            self.assertEqual(rows, {'a': {'upload': 1, 'download': 1}, 'b': {'upload': 1, 'download': 1},
                                    'new': {'answered': 1}}, 'one approved since keeps its own ticks')
            rows['a']['upload'] = 0
            step.execute()
            self.assertEqual(rows['a']['upload'], 0, 'a tick taken away stays away')
        self.assertIn(name + '\n', (ROOT / APP / 'patches.txt').read_text(encoding='utf-8'))


class Texts(unittest.TestCase):
    def test_the_agreed_texts_are_on_the_page(self):
        page = (ROOT / APP / 'public/thin_client_sessions/web_sites.js').read_text(encoding='utf-8')
        for text in ('Is it for our work?', 'Can people sign in with a personal account?', 'Can files be sent out through it?',
                     'Upload files', 'Download files', W.TEXT_NEVER, *W.TEXT_GUIDELINE.values(),
                     'Write why it is still needed. The other administrators will see it.', "'Approve anyway'", "'Go back'",
                     "'Why do you refuse? '", ' will see this.', ' asks for ', '. Reason: '):
            self.assertIn(text, page)

    def test_every_code_and_setting_is_in_the_guide(self):
        guide = (ROOT / 'docs/guides/thin-client-web.md').read_text(encoding='utf-8')
        code = ''.join((ROOT / APP / path).read_text(encoding='utf-8') for path in (
            'thinclient_sessions/web_sites_api.py', 'thinclient_sessions/web_sites.py',
            'cloud_integrations/doctype/thin_client_web_sites/thin_client_web_sites.py'))
        codes = set(re.findall(r"'error': '(\w+)'", code)) | set(re.findall(r"(?:Invalid|Asks)\('(\w+)'", code)) \
            | set(re.findall(r"\b(web_(?:setting|list)_\w+)", code)) | set(W.GUIDELINES) | set(W.SETTINGS) | {'all_thin_clients_new'}
        self.assertGreater(len(codes), 15)
        for one in sorted(codes - {'ws_unavailable', 'ws_not_work'}):
            self.assertTrue(f'`{one}`' in guide, one)


try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, 'Playwright is not here')
class InABrowser(unittest.TestCase):
    """The page itself, headless, with a server that answers from a list."""

    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        try:
            cls.browser = cls.play.chromium.launch(channel='chrome')
        except Exception as error:  # noqa: BLE001
            cls.play.stop()
            raise unittest.SkipTest('Chrome is not here') from error

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()

    def page(self, replies):
        """replies: {call: [answers, the last one again and again]}; self.sent: what the page posted."""
        self.sent = []
        html = (ROOT / APP / 'www/thin-client-web-sites.html').read_text(encoding='utf-8')
        html = re.sub(r'<script defer[^>]*></script>|<link rel="stylesheet"[^>]*>', '', html).replace('{{ csrf_token|e }}', 't')
        script = (ROOT / APP / 'public/thin_client_sessions/web_sites.js').read_text(encoding='utf-8')
        page = self.browser.new_page()
        self.addCleanup(page.close)

        def reply(route):
            url = route.request.url
            if '/api/' not in url:
                return route.fulfill(status=200, content_type='text/html; charset=utf-8', body=html.replace(
                    '</body>', '<script>' + script + '</script></body>'))
            name = url.rsplit('.', 1)[-1]
            if route.request.method == 'POST':
                self.sent.append((name, route.request.post_data_json))
            answers = replies[name]
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps({'message': answers.pop(0) if len(answers) > 1 else answers[0]}))
        page.route('**/*', reply)
        page.goto('https://erp.example.com/thin-client-web-sites')
        page.wait_for_selector('#ws-save')
        page.wait_for_timeout(150)
        return page

    LIST = {'version': 'v1', 'sites': [{'id': 'tax', 'name': 'Tax', 'address': 'https://tax.example/', 'host': 'tax.example',
                                        'media': False, 'upload': False, 'download': True, 'addresses': [], 'blocked': []}]}
    ASKED = {'requests': [{'id': 'r1', 'host': 'shop.example', 'person': 'Ravi', 'reason': '<b>order</b>', 'asked': 1}]}

    def test_a_request_is_approved_with_the_questions_and_a_reason(self):
        page = self.page({'get': [self.LIST], 'requests': [self.ASKED, {'requests': []}],
                          'decide': [{'ok': False, 'error': 'needs_why', 'broken': ['personal_send_out']}, {'ok': True}]})
        card = page.locator('#ws-requests')
        self.assertIn('Ravi asks for shop.example. Reason: <b>order</b>', card.inner_text())
        card.locator('text=Approve').click()
        self.assertEqual(self.sent, [], 'not before the three answers')
        for row, answer in enumerate(('Yes', 'Yes', 'No')):
            card.locator('.ws-ask').nth(row).locator(f'text={answer}').click()
        card.locator('text=Upload files').click()
        card.locator('text=Approve').click()
        page.wait_for_selector('#ws-say')
        self.assertEqual(page.inner_text('#ws-say-text'),
                         'This does not follow the guidelines: people can send files out with a personal account. '
                         'Write why it is still needed. The other administrators will see it.')
        page.click('text=Approve anyway')
        self.assertEqual(len(self.sent), 1, 'not without a reason')
        page.fill('#ws-say textarea', 'Tender')
        page.click('text=Approve anyway')
        page.wait_for_timeout(200)
        self.assertEqual(self.sent[1], ('decide', {'id': 'r1', 'approve': True, 'name': 'shop.example', 'work': True,
                                                   'personal': True, 'send_out': False, 'upload': True, 'why': 'Tender'}))
        self.assertFalse(card.is_visible())

    def test_a_half_filled_card_outlives_a_decision_on_another_one(self):
        two = {'requests': [*self.ASKED['requests'], {'id': 'r2', 'host': 'bank.example', 'person': 'Ann', 'reason': 'Pay', 'asked': 2}]}
        page = self.page({'get': [self.LIST], 'requests': [two, {'requests': [two['requests'][1]]}], 'decide': [{'ok': True}]})
        first, second = (page.locator('.ws-request').nth(n) for n in (0, 1))
        second.locator('.ws-ask').nth(1).locator('text=Yes').click()
        second.locator('text=Download files').click()
        second.locator('.pn-form input').fill('Our bank')
        first.locator('button:has-text("Refuse")').click()
        page.fill('#ws-say textarea', 'No')
        page.click('#ws-say button:has-text("Refuse")')
        page.wait_for_timeout(200)
        [card] = page.locator('.ws-request').all()
        self.assertIn('bank.example', card.inner_text())
        self.assertEqual(card.locator('.pn-form input').input_value(), 'Our bank')
        self.assertEqual(card.locator('input:checked').count(), 2)
        for row in (0, 2):
            card.locator('.ws-ask').nth(row).locator('text=No').click()
        card.locator('text=Approve').click()
        page.wait_for_timeout(200)
        self.assertEqual(self.sent[-1], ('decide', {'id': 'r2', 'approve': True, 'name': 'Our bank', 'work': False, 'personal': True,
                                                    'send_out': False, 'download': True}))

    def test_a_list_in_force_that_cannot_be_taken_over_is_named(self):
        said = 'This is not a web address: https://b.example:8443/.'
        page = self.page({'get': [{'version': 'v0', 'sites': [], 'message': said}], 'requests': [{'requests': []}]})
        self.assertEqual(page.inner_text('#ws-status'), said)

    def test_refuse_and_never(self):
        page = self.page({'get': [self.LIST], 'requests': [self.ASKED],
                          'decide': [{'ok': True}, {'ok': False, 'error': 'never', 'message': W.TEXT_NEVER}]})
        page.locator('#ws-requests button:has-text("Refuse")').click()
        self.assertEqual(page.inner_text('#ws-say-text'), 'Why do you refuse? Ravi will see this.')
        page.click('#ws-say >> text=Go back')
        self.assertEqual(self.sent, [])
        page.locator('#ws-requests button:has-text("Refuse")').click()
        page.fill('#ws-say textarea', 'Use Drive')
        page.click('#ws-say button:has-text("Refuse")')
        page.wait_for_timeout(200)
        self.assertEqual(self.sent, [('decide', {'id': 'r1', 'approve': False, 'why': 'Use Drive'})])
        for row in range(3):
            page.locator('#ws-requests .ws-ask').nth(row).locator('text=No').click()
        page.locator('#ws-requests >> text=Approve').click()
        page.wait_for_selector('#ws-say')
        self.assertEqual(page.inner_text('#ws-say-text'), W.TEXT_NEVER)
        page.click('#ws-say >> text=OK')
        self.assertEqual(page.locator('#ws-say').count(), 0)

    def test_a_new_site_asks_first_and_a_decision_keeps_what_waits_for_save(self):
        more = copy.deepcopy(self.LIST)
        more['version'] = 'v2'
        more['sites'].append({**more['sites'][0], 'id': 'shop', 'name': 'Shop', 'host': 'shop.example', 'address': 'https://shop.example/'})
        page = self.page({'get': [self.LIST, more], 'requests': [self.ASKED], 'decide': [{'ok': True}],
                          'save': [{'ok': False, 'error': 'needs_why', 'broken': ['not_work'], 'index': 2},
                                   {**more, 'ok': True, 'message': W.TEXT_SAVED}]})
        page.locator('#ws-sites >> text=Upload files').first.click()
        for row in range(3):
            page.locator('#ws-requests .ws-ask').nth(row).locator('text=No').click()
        page.locator('#ws-requests >> text=Approve').click()
        page.wait_for_timeout(200)
        self.assertEqual(page.locator('.ws-site').count(), 2)
        self.assertTrue(page.evaluate('cloudUnsaved()'), 'the tick still waits')
        page.fill('#ws-new-name', 'New'), page.fill('#ws-new-address', 'new.example')
        page.click('#ws-add-site')
        page.click('#ws-save')
        self.assertEqual([n for n, _b in self.sent], ['decide'], 'the questions first')
        for row in range(3):
            page.locator('.ws-questions .ws-ask').nth(row).locator('text=No').click()
        page.click('#ws-save')
        page.fill('#ws-say textarea', 'Needed')
        page.click('text=Approve anyway')
        page.wait_for_timeout(200)
        name, body = self.sent[-1]
        self.assertEqual((name, body['version'], [s['id'] for s in body['sites']]), ('save', 'v2', ['tax', 'shop', '']))
        self.assertEqual((body['sites'][0]['upload'], body['sites'][2]['work'], body['sites'][2]['why']), (True, False, 'Needed'))
        self.assertEqual(page.inner_text('#ws-status'), W.TEXT_SAVED)
        self.assertFalse(page.evaluate('cloudUnsaved()'))


if __name__ == '__main__':
    unittest.main()
