"""Outside communication through the company's Telegram bot (P178, first part): the rules, and the real
`outside_chat` modules and the real chat bot (`chat_rooms.matrix.Bot`) on a small Frappe. Only Frappe, Telegram
(the one function `telegram.http`) and the chat server (an in-memory one behind the bot's transport) are stood in
for; the records' own `validate` and `on_trash` run on every save and delete.

These checks fail if the bot's address takes a call without Telegram's secret or with a wrong one, or reads its
body first; if someone else's number shared as a contact is accepted or kept; if a message lands in a department
the rules do not give (a reply about a record, one relationship, several with a menu of only the allowed ones,
unknown, duplicate or doubtful to the front desk); if a person who is not on a room's list, or project staff, gets
or stays in an outside room, or their words reach an outsider; if the outsider is shown who wrote; if a saved
message can be changed or deleted, by hand or by the service, or an outsider's edit overwrites the first version;
if the token or the secret shows up in a log line, an error, an alert, a record or an answer; if anything works
while the feature switch is off; or if a setting leaves its range.
"""
import ast
import json
import re
import sys
import types
import unittest
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
APP = ROOT / 'erpnext_drive_integrations'
MODULE = APP / 'outside_chat'

# ---------- a small Frappe ----------
fake = types.ModuleType('frappe')
fake.conf = {}
fake.session = types.SimpleNamespace(user='Guest')
fake.local = types.SimpleNamespace(response={})
fake.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_patch=False)
fake.whitelist = lambda **_: (lambda f: f)
fake._ = lambda s: s
for _name in ('ValidationError', 'AuthenticationError', 'PermissionError', 'DoesNotExistError', 'QueryDeadlockError',
              'QueryTimeoutError'):
    setattr(fake, _name, type(_name, (Exception,), {}))
LOGGED, JOBS, COMMITS, ALERTS, READS, MAILS, MAIL_FAILS = [], [], [], [], [], [], []
TABLES, SINGLES = {}, {}
CONNECTION, LOCKS = [1], {}    # which database connection speaks now, and who holds the database's named locks
NOW = [datetime(2026, 12, 5, 10, 0, 0)]
COUNTER = [0]
BODY, HEADERS = [b''], {}


def throw(message, exc=None):
    raise (exc or fake.ValidationError)(message)


fake.throw = throw
fake.log_error = lambda *a, **k: LOGGED.append((a, k))


def sendmail(recipients=None, subject=None, message=None, **_):
    """The business system's mail queue (second part: the fallback when Telegram does not deliver)."""
    if MAIL_FAILS:
        raise RuntimeError(f'mail to {recipients} failed: {message}')   # as a mail library would say it
    MAILS.append({'to': list(recipients), 'subject': subject, 'message': message})


fake.sendmail = sendmail
fake.has_permission = lambda doctype, ptype='read', doc=None: not str(doc or '').startswith('SECRET')
utils = types.ModuleType('frappe.utils')
utils.now_datetime = lambda: NOW[0]
utils.get_datetime = lambda value: value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
utils.add_days = lambda value, days: value + timedelta(days=days)
utils.add_to_date = lambda value, hours=0, **_: value + timedelta(hours=hours)
utils.get_url = lambda path='': 'https://erp.example.com' + (path or '')
utils.cint = lambda value: int(value or 0)
utils.escape_html = lambda value: value
password = types.ModuleType('frappe.utils.password')
password.get_encryption_key = lambda: 'site-key-for-tests'
limiter = types.ModuleType('frappe.rate_limiter')
LIMITS = []
limiter.rate_limit = lambda **kw: (LIMITS.append(kw) or (lambda f: f))
model = types.ModuleType('frappe.model')
document = types.ModuleType('frappe.model.document')
document.Document = object
fake.utils = utils
sys.modules.update({'frappe': fake, 'frappe.utils': utils, 'frappe.utils.password': password,
                    'frappe.rate_limiter': limiter, 'frappe.model': model, 'frappe.model.document': document})


class Cache:
    def __init__(self):
        self.store, self.until = {}, {}

    def make_key(self, key):
        return key

    def get(self, key):
        if key in self.until and NOW[0] >= self.until[key]:
            self.store.pop(key, None)
        value = self.store.get(key)
        return value.encode() if isinstance(value, str) else value     # as Redis answers

    def set(self, key, value, ex=None, nx=False):
        if nx and self.get(key) is not None:
            return None
        self.store[key] = value
        self.until.pop(key, None)
        if ex:
            self.until[key] = NOW[0] + timedelta(seconds=ex)
        return True

    def sadd(self, key, *values):
        self.store.setdefault(key, set()).update(v.encode() for v in values)

    def srem(self, key, *values):
        self.store.get(key, set()).difference_update(v.encode() for v in values)

    def smembers(self, key):
        return set(self.store.get(key, ()))

    def pipeline(self):
        cache, ops = self, []

        class Pipe:
            def incrby(self, name, n):
                ops.append(name)

            def expire(self, name, seconds):
                pass

            def execute(self):
                cache.store[ops[0]] = int(cache.store.get(ops[0]) or 0) + 1
                return [cache.store[ops[0]]]
        return Pipe()


fake.cache = Cache()
TooLong = type('JobTimeoutException', (Exception,), {})     # rq's own is an Exception too
TIMEOUTS = types.ModuleType('rq.timeouts')
TIMEOUTS.JobTimeoutException = TooLong


def _match(row, filters):
    for key, want in (filters or {}).items():
        have = row.get(key)
        if isinstance(want, (list, tuple)):
            if want[0] == '<':
                if not (have and have < want[1]):
                    return False
                continue
            assert want[0] in ('in', 'is'), want
            if want[0] == 'is':
                assert want[1] in ('set', 'not set'), want
                if (have not in (None, '')) != (want[1] == 'set'):
                    return False
            elif have not in want[1]:
                return False
        elif have != want:
            return False
    return True


class Row(dict):
    __getattr__ = dict.get


class DB:
    def rows(self, doctype, filters):
        if isinstance(filters, str):
            row = TABLES.get(doctype, {}).get(filters)
            return [row] if row else []
        return [r for r in TABLES.get(doctype, {}).values() if _match(r, filters)]

    def get_value(self, doctype, filters, fields='name', as_dict=False, **_):
        rows = self.rows(doctype, filters)
        if not rows:
            return None
        if isinstance(fields, (list, tuple)):
            assert as_dict, 'several fields are read as a dict here'
            return Row({f: rows[0].get(f) for f in fields})
        return rows[0].get(fields)

    def exists(self, doctype, filters=None):
        if doctype == 'DocType':
            return filters in TABLES or filters in SINGLES
        rows = self.rows(doctype, filters)
        return rows[0]['name'] if rows else None

    def set_value(self, doctype, name, field, value=None, update_modified=True):
        TABLES[doctype][name].update(field if isinstance(field, dict) else {field: value})
        if update_modified:
            TABLES[doctype][name]['modified'] = NOW[0]

    def get_singles_dict(self, doctype, cast=False):
        return dict(SINGLES.get(doctype, {}))

    def get_single_value(self, doctype, key):
        return SINGLES.get(doctype, {}).get(key)

    def set_single_value(self, doctype, key, value):
        SINGLES.setdefault(doctype, {})[key] = value

    def sql(self, query, values=()):
        """Only named locks are asked for here. One connection holds one until it gives it back or ends."""
        verb, name = re.fullmatch(r"select (get_lock|release_lock)\((concat\(database\(\), '[^']+'\))(?:, 0)?\)", query).groups()
        if verb == 'get_lock':
            return ((int(LOCKS.setdefault(name, CONNECTION[0]) == CONNECTION[0]),),)
        if LOCKS.get(name) == CONNECTION[0]:
            del LOCKS[name]
        return ((1,),)

    def savepoint(self, name):
        pass

    def rollback(self, save_point=None):
        pass

    def commit(self):
        COMMITS.append(1)


fake.db = DB()


def get_all(doctype, filters=None, pluck=None, fields=None, **_):
    rows = fake.db.rows(doctype, filters)
    return [r.get(pluck) for r in rows] if pluck else [dict(r) for r in rows]


fake.get_all = get_all


class Flags(types.SimpleNamespace):
    def get(self, key, default=None):
        return getattr(self, key, default)


CONTROLLERS = {}


class Doc:
    """A record as Frappe hands it to its controller: the real `validate`, `on_update` and `on_trash` run."""

    def __init__(self, data, stored=None):
        object.__setattr__(self, '_d', dict(data))
        object.__setattr__(self, '_before', dict(stored) if stored is not None else None)
        object.__setattr__(self, 'flags', Flags())

    def __getattr__(self, key):
        return self._d.get(key)

    def __setattr__(self, key, value):
        self._d[key] = value

    def get(self, key, default=None):
        return self._d.get(key, default)

    def set(self, key, value):
        self._d[key] = value

    @property
    def doctype(self):
        return self._d['doctype']

    @property
    def name(self):
        return self._d.get('name')

    def is_new(self):
        return self._before is None

    def get_doc_before_save(self):
        return Row(self._before) if self._before is not None else None

    def _run(self, method):
        controller = CONTROLLERS.get(self.doctype)
        if controller and hasattr(controller, method):
            getattr(controller, method)(self)

    def insert(self, ignore_permissions=False):
        COUNTER[0] += 1
        if not self._d.get('name'):
            self._d['name'] = 'oc%05d' % COUNTER[0]
        self._d['creation'] = NOW[0] + timedelta(microseconds=COUNTER[0])
        self._d['modified'] = NOW[0]
        self._run('validate')
        TABLES.setdefault(self.doctype, {})[self.name] = dict(self._d)
        object.__setattr__(self, '_before', dict(self._d))
        self._run('on_update')
        return self

    def save(self, ignore_permissions=False):
        assert self._before is not None, 'saved before it was inserted'
        self._run('validate')
        self._d['modified'] = NOW[0]
        TABLES[self.doctype][self.name] = dict(self._d)
        object.__setattr__(self, '_before', dict(self._d))
        self._run('on_update')

    def delete(self, ignore_permissions=False):
        self._run('on_trash')
        TABLES[self.doctype].pop(self.name)


def get_doc(arg, name=None, for_update=False):
    if isinstance(arg, dict):
        return Doc(arg)
    if name not in TABLES.get(arg, {}):
        raise fake.DoesNotExistError(name)
    return Doc(TABLES[arg][name], stored=TABLES[arg][name])


fake.get_doc = get_doc
fake.get_request_header = lambda name: HEADERS.get(name)


def _get_data(cache=True):
    READS.append(1)
    return BODY[0]


fake.request = types.SimpleNamespace(get_data=_get_data)


def enqueue(method, queue=None, enqueue_after_commit=False, **kwargs):
    assert enqueue_after_commit is True, 'a job reads what the request saved: it starts after the save'
    JOBS.append((method, kwargs))


fake.enqueue = enqueue

from erpnext_drive_integrations.admin_alerts import api as inbox  # noqa: E402
from erpnext_drive_integrations.chat_rooms import sync as chat_sync  # noqa: E402
from erpnext_drive_integrations.chat_rooms.matrix import Bot, ChatError  # noqa: E402
from erpnext_drive_integrations.outside_chat import api, rooms, rules, service, telegram  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_consent import outside_chat_consent  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_contact import outside_chat_contact  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_member import outside_chat_member  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_message import outside_chat_message  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_room import outside_chat_room  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_route import outside_chat_route  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_settings import outside_chat_settings  # noqa: E402
from erpnext_drive_integrations.outside_chat.doctype.outside_chat_thread import outside_chat_thread  # noqa: E402
from erpnext_drive_integrations.phone_app import crash  # noqa: E402

CONTROLLERS.update({
    rules.ROOM: outside_chat_room.OutsideChatRoom, rules.MEMBER: outside_chat_member.OutsideChatMember,
    rules.ROUTE: outside_chat_route.OutsideChatRoute, rules.CONTACT: outside_chat_contact.OutsideChatContact,
    rules.THREAD: outside_chat_thread.OutsideChatThread, rules.MESSAGE: outside_chat_message.OutsideChatMessage,
    rules.SETTINGS_DOCTYPE: outside_chat_settings.OutsideChatSettings,
    rules.CONSENT: outside_chat_consent.OutsideChatConsent})

# Made-up values in the form the real ones have. They must never appear anywhere but in the call to Telegram.
TOKEN = '123456789:' + 'Abc-def_GHI' * 3 + 'xy'
SECRET = 'hook-secret_' + '0123456789abcdef' * 2
CHAT_TOKEN = 'chat-bot-token-for-tests'
SERVER = 'chat.example.com'
BOT = '@erp:' + SERVER
ASHA, BEN, FAY, SAM, ADMIN = ('asha@example.com', 'ben@example.com', 'fay@example.com', 'sam@example.com',
                              'admin@example.com')
PURCHASE, ACCOUNTS, HR_DEPT = 'Purchase - EX', 'Accounts - EX', 'Human Resources - EX'


class Telegram:
    """Telegram, behind the one function every call goes through."""

    def __init__(self):
        self.calls, self.fail, self.next_id, self.silent = [], None, 900, set()

    def http(self, url, payload, timeout):
        assert url.startswith(f'{telegram.API}/bot{TOKEN}/'), 'the call does not carry the bot\'s token'
        method = url.rsplit('/', 1)[1]
        self.calls.append((method, payload))
        if self.fail == 'blocked':
            return 403, {'ok': False, 'error_code': 403, 'description': 'Forbidden: bot was blocked by the user'}
        if self.fail == 'error':
            raise RuntimeError(f'connection to {url} failed')   # as an HTTP library would say it: with the address
        if self.fail == 'down':
            return 502, {}
        if self.fail == 'late':
            raise TooLong('the job ran too long')
        if self.fail == 'silent' or payload.get('chat_id') in self.silent:
            raise telegram.TelegramError(telegram.UNREACHABLE)
        if method == 'sendMessage':
            self.next_id += 1
            return 200, {'ok': True, 'result': {'message_id': self.next_id}}
        return 200, {'ok': True, 'result': True}

    def sent(self, chat_id=None):
        return [p for m, p in self.calls if m == 'sendMessage' and (chat_id is None or p['chat_id'] == chat_id)]


class ChatServer:
    """The chat server in memory, behind the real bot's transport: rooms, members, messages."""

    def __init__(self):
        self.rooms, self.aliases, self.accounts, self.count, self.down = {}, {}, set(), 0, False
        self.silent, self.waits = set(), []     # rooms (or 'all') without any answer, and how often somebody waited for one

    def room(self, alias_or_id):
        return self.rooms[self.aliases.get(alias_or_id, alias_or_id)]

    def say(self, room_id, sender, content):
        """A person writes in a room with their own chat app."""
        self.count += 1
        event = {'type': 'm.room.message', 'sender': sender, 'event_id': '$m%d' % self.count, 'content': content}
        self.rooms[room_id]['events'].append(event)
        return event['event_id']

    def redact(self, room_id, sender, target):
        """A person removes a message in a room with their own chat app. The chat server empties the message."""
        self.count += 1
        event = {'type': 'm.room.redaction', 'sender': sender, 'event_id': '$x%d' % self.count, 'redacts': target,
                 'content': {'redacts': target}}
        for other in self.rooms[room_id]['events']:
            if other['event_id'] == target:
                other['content'] = {}
        self.rooms[room_id]['events'].append(event)
        return event['event_id']

    def send(self, method, url, headers, body, timeout):
        assert headers['Authorization'] == 'Bearer ' + CHAT_TOKEN
        if self.down:
            return 502, b''
        silent = 'all' in self.silent or next((r for r in self.silent if urllib.parse.quote(r) in url or r in urllib.parse.unquote(url)), None)
        if silent:
            self.waits.append(silent)
            raise ChatError('The chat server could not be reached.')
        parsed = urllib.parse.urlsplit(url)
        path = urllib.parse.unquote(parsed.path).split('/_matrix/client/v3', 1)[1]
        query = dict(urllib.parse.parse_qsl(parsed.query))
        data = json.loads(body) if body else None
        ok = lambda value: (200, json.dumps(value).encode())  # noqa: E731
        if path.startswith('/directory/room/'):
            room_id = self.aliases.get(path.split('/directory/room/')[1])
            return ok({'room_id': room_id}) if room_id else (404, b'{}')
        if path == '/createRoom':
            self.count += 1
            room_id = '!r%d:%s' % (self.count, SERVER)
            self.aliases['#%s:%s' % (data['room_alias_name'], SERVER)] = room_id
            self.rooms[room_id] = {'name': data['name'], 'topic': data['topic'], 'creator': BOT, 'events': [],
                                   'levels': data['power_level_content_override'], 'kicked': [],
                                   'federate': data['creation_content'].get('m.federate'),
                                   'members': {BOT: 'join', **{who: 'join' for who in data['invite']}}}
            return ok({'room_id': room_id})
        if path.startswith('/profile/'):
            return ok({}) if path.split('/profile/')[1] in self.accounts else (404, b'{}')
        room_id, rest = path.split('/rooms/', 1)[1].split('/', 1)
        room = self.rooms[room_id]
        if rest == 'state':
            return ok([{'type': 'm.room.create', 'sender': room['creator'], 'content': {}}])
        if rest == 'members':
            return ok({'chunk': [{'state_key': who, 'content': {'membership': state}}
                                 for who, state in room['members'].items()]})
        if rest == 'invite':
            room['members'][data['user_id']] = 'join'   # invitations from our own server are accepted by themselves
            return ok({})
        if rest == 'kick':
            room['members'].pop(data['user_id'], None)
            room['kicked'].append(data['user_id'])
            return ok({})
        if rest == 'state/m.room.name':
            if method == 'PUT':
                room['name'] = data['name']
            return ok({'name': room['name']})
        if rest.startswith('send/m.room.message/'):
            key = rest.split('/', 2)[2]
            for event in room['events']:
                if event.get('key') == key:
                    return ok({'event_id': event['event_id']})
            self.count += 1
            event = {'type': 'm.room.message', 'sender': BOT, 'event_id': '$b%d' % self.count, 'content': data,
                     'key': key}
            room['events'].append(event)
            return ok({'event_id': event['event_id']})
        if rest == 'messages':
            if query['dir'] == 'b':
                return ok({'start': str(len(room['events'])), 'chunk': room['events'][-1:]})
            types = json.loads(query['filter'])['types']
            assert types == ['m.room.message', 'm.room.redaction'], 'messages, their edits, and removals are read'
            start = int(query['from'])
            chunk = room['events'][start:start + int(query['limit'])]
            return ok({'chunk': [{k: v for k, v in e.items() if k != 'key'} for e in chunk if e['type'] in types],
                       'end': str(start + len(chunk))})
        return 404, b'{}'

    def thread_texts(self, room_id, root=None):
        """What the bot and the members wrote in a room (or one thread of it), in order."""
        out = []
        for event in self.rooms[room_id]['events']:
            relation = event['content'].get('m.relates_to') or {}
            if root is None or relation.get('event_id') == root or event['event_id'] == root:
                out.append((event['sender'], event['content'].get('body')))
        return out


TG, CHAT = [None], [None]
# The admin inbox: its real check of an alert's text runs; only the saving is stood in for.
alerts = types.SimpleNamespace(
    validate=inbox.validate,
    upsert=lambda source, alert: ALERTS.append((source, alert['key'], alert['severity'], alert['state'],
                                                alert['title'] + ' ' + alert['detail'])))


def user(name, chat_name=None, department=None, enabled=1, employee=True):
    TABLES['User'][name] = {'name': name, 'enabled': enabled, 'user_type': 'System User',
                            'custom_chat_name': chat_name}
    if employee:
        TABLES['Employee']['EMP-' + name] = {'name': 'EMP-' + name, 'user_id': name, 'status': 'Active',
                                             'department': department}
    if chat_name:
        CHAT[0].accounts.add('@%s:%s' % (chat_name, SERVER))


def by_hand(values):
    """A record as the admin saves it in the Desk: through the record's own checks, without the service's mark."""
    return fake.get_doc(values).insert()


def setup():
    TABLES.clear(), SINGLES.clear(), LOGGED.clear(), JOBS.clear(), COMMITS.clear(), ALERTS.clear(), READS.clear()
    MAILS.clear(), MAIL_FAILS.clear()
    LOCKS.clear()
    CONNECTION[0] = 1
    HEADERS.clear()
    fake.cache.store.clear()
    fake.conf.clear()
    fake.conf.update({'cloud_features': {'outside_chat': True},
                      'cloud_outside_chat': {'bot_token': TOKEN, 'webhook_secret': SECRET},
                      'chat_rooms': {'url': 'http://chat-synapse:8008', 'server_name': SERVER, 'token': CHAT_TOKEN}})
    fake.local.response = {}
    NOW[0] = datetime(2026, 12, 5, 10, 0, 0)
    TG[0], CHAT[0] = Telegram(), ChatServer()
    for doctype in ('User', 'Employee', 'Supplier', 'Customer', 'Contact', 'Contact Phone', 'Dynamic Link',
                    'Field Site', 'Field Site Member', 'Field Worker Assignment', rules.ROOM, rules.MEMBER,
                    rules.ROUTE, rules.CONTACT, rules.THREAD, rules.MESSAGE, rules.CONSENT):
        TABLES[doctype] = {}
    SINGLES[rules.SETTINGS_DOCTYPE] = {}
    user(ASHA, 'asha.d', PURCHASE)
    user(BEN, 'ben.k', ACCOUNTS)
    user(FAY, 'fay.r', 'Administration - EX')
    user(SAM, 'sam.p', PURCHASE)
    user(ADMIN, 'adi.m', None, employee=False)
    TABLES['Field Site']['SITE-1'] = {'name': 'SITE-1', 'enabled': 1}
    TABLES['Field Site Member']['m1'] = {'name': 'm1', 'parent': 'SITE-1', 'parenttype': 'Field Site', 'user': SAM,
                                         'enabled': 1}
    party = lambda kind, name, number=None, disabled=0: TABLES[kind].__setitem__(  # noqa: E731
        name, {'name': name, 'mobile_no': number, 'disabled': disabled})
    party('Supplier', 'SUP-1', '98765 00001')          # the number copied onto the supplier, without a country code
    party('Supplier', 'SUP-2')                         # the number only on its contact's phone rows
    TABLES['Contact']['C-2'] = {'name': 'C-2', 'mobile_no': None, 'phone': None}
    TABLES['Contact Phone']['p2'] = {'name': 'p2', 'parent': 'C-2', 'parenttype': 'Contact', 'phone': '+91 98765-00002'}
    TABLES['Dynamic Link']['l2'] = {'name': 'l2', 'parent': 'C-2', 'parenttype': 'Contact',
                                    'link_doctype': 'Supplier', 'link_name': 'SUP-2'}
    party('Customer', 'CUS-3', '09876500003')
    party('Supplier', 'SUP-4', '9876500004')           # the same firm is a supplier and a customer
    party('Customer', 'CUS-4', '919876500004')
    party('Supplier', 'SUP-5A', '9876500005')          # two suppliers hold one number
    party('Supplier', 'SUP-5B', '9876500005')
    party('Supplier', 'SUP-6', '9876500006', disabled=1)
    for name, label, department, desk in (('PUR', 'Purchase', PURCHASE, 0), ('ACC', 'Accounts', ACCOUNTS, 0),
                                          ('HR', 'HR', HR_DEPT, 0), ('DESK', 'Front desk', None, 1)):
        by_hand({'doctype': rules.ROOM, 'name': name, 'label': label, 'department': department,
                 'front_desk': desk, 'enabled': 1})
    for room, who in (('PUR', ASHA), ('ACC', BEN), ('DESK', FAY)):
        by_hand({'doctype': rules.MEMBER, 'room': room, 'user': who, 'enabled': 1})
    by_hand({'doctype': rules.ROUTE, 'contact_type': 'Supplier', 'room': 'PUR'})
    by_hand({'doctype': rules.ROUTE, 'contact_type': 'Customer', 'room': 'ACC'})
    JOBS.clear()


def run_jobs():
    while JOBS:
        method, kwargs = JOBS.pop(0)
        module, name = method.rsplit('.', 1)
        getattr(sys.modules[module], name)(**kwargs)


UPDATE = [1000]


def hook(payload, secret=SECRET, raw=None):
    """One call to the bot's address, as Telegram makes it; then the jobs it queued."""
    UPDATE[0] += 1
    body = raw if raw is not None else json.dumps(dict(payload, update_id=payload.get('update_id', UPDATE[0])))
    BODY[0] = body.encode() if isinstance(body, str) else body
    HEADERS.clear()
    if secret is not None:
        HEADERS[telegram.HEADER] = secret
    fake.local.response = {}
    before = len(COMMITS)
    answer = api.telegram()
    assert len(COMMITS) == before, 'the request handler commits by itself'
    run_jobs()
    return answer


MESSAGE_ID = [100]


def message(sender, text=None, reply_to=None, name='Ravi', **more):
    MESSAGE_ID[0] += 1
    body = {'message_id': MESSAGE_ID[0], 'date': 1796464800, 'chat': {'id': sender, 'type': 'private'},
            'from': {'id': sender, 'is_bot': False, 'first_name': name}}
    if text is not None:
        body['text'] = text
    if reply_to:
        body['reply_to_message'] = {'message_id': reply_to}
    body.update(more)
    return {'message': body}


def share(sender, number, of=None):
    return message(sender, contact={'phone_number': number, 'user_id': sender if of is None else of,
                                    'first_name': 'Ravi'})


def press(sender, data):
    return {'callback_query': {'id': 'cb-1', 'from': {'id': sender, 'is_bot': False, 'first_name': 'Ravi'},
                               'data': data, 'message': {'message_id': 77, 'chat': {'id': sender, 'type': 'private'}}}}


def verified(sender, number):
    hook(message(sender, '/start'))
    return hook(share(sender, number))


_pull = rooms.pull


def pull():
    """The minute's reading of the rooms, and then the jobs it queued."""
    done = _pull()
    run_jobs()
    return done


rooms.pull = pull


def next_minute():
    NOW[0] += timedelta(minutes=1)


def log(**filters):
    rows = [r for r in TABLES[rules.MESSAGE].values() if _match(r, filters)]
    return sorted(rows, key=lambda r: r['creation'])


def room_id(name):
    return TABLES[rules.ROOM][name]['matrix_room_id']


def contact_of(sender):
    return next(r for r in TABLES[rules.CONTACT].values() if r['telegram_user_id'] == str(sender))


def thread_of(sender, room):
    return next((r for r in TABLES[rules.THREAD].values()
                 if r['outsider'] == contact_of(sender)['name'] and r['room'] == room), None)


def everything_written():
    """Every place a secret could leak to: the records, the logs, the alerts, the queue, the cache."""
    return json.dumps([TABLES, LOGGED, ALERTS, JOBS, MAILS, fake.cache.store, fake.local.response,
                       [r['events'] for r in CHAT[0].rooms.values()]], default=str)


class Site(unittest.TestCase):
    def setUp(self):
        rq = mock.patch.dict(sys.modules, {'rq': types.ModuleType('rq'), 'rq.timeouts': TIMEOUTS})
        rq.start()
        self.addCleanup(rq.stop)
        setup()
        patches = [mock.patch.object(telegram, 'http', lambda url, payload, timeout: TG[0].http(url, payload, timeout)),
                   mock.patch.object(chat_sync, 'bot', lambda: Bot('http://chat-synapse:8008', SERVER, CHAT_TOKEN,
                                                                   send=CHAT[0].send)),
                   mock.patch.object(crash, '_alerts', lambda: alerts)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        rooms.sync()
        TG[0].calls.clear()

    def refused(self, code, call, exc=None):
        fake.local.response = {}
        with self.assertRaises(exc or fake.ValidationError):
            call()
        self.assertEqual(fake.local.response.get('code'), code)


# ---------- the rules, without a site ----------

class Rules(unittest.TestCase):
    def test_every_setting_has_a_default_inside_its_range_and_refuses_a_value_outside_it(self):
        for spec in rules.SETTINGS:
            self.assertTrue(spec['low'] <= spec['default'] <= spec['high'], spec['key'])
            self.assertEqual(rules.checked_setting(spec['key'], None), spec['default'])
            self.assertEqual(rules.checked_setting(spec['key'], str(spec['low'])), spec['low'])
            for wrong in (spec['low'] - 1, spec['high'] + 1, 'many', 1.5, True):
                with self.assertRaises(ValueError, msg=(spec['key'], wrong)):
                    rules.checked_setting(spec['key'], wrong)
        # A stored value out of range (set before a range was narrowed) falls back to the default.
        self.assertEqual(rules.settings_from({'delivery_tries': 500})['delivery_tries'], 5)

    def test_only_a_person_s_private_chat_is_read(self):
        ok = dict(message(7, 'hello'), update_id=1)
        self.assertEqual(rules.read_update(ok)['text'], 'hello')
        group = dict(message(7, 'hello'), update_id=1)
        group['message']['chat'] = {'id': -100, 'type': 'group'}
        robot = dict(message(7, 'hello'), update_id=1)
        robot['message']['from']['is_bot'] = True
        other_chat = dict(message(7, 'hello'), update_id=1)
        other_chat['message']['chat']['id'] = 8
        for wrong in (group, robot, other_chat, {'update_id': 1, 'channel_post': ok['message']}, {'message': {}},
                      dict(ok, update_id='1'), None, []):
            self.assertIsNone(rules.read_update(wrong))
        photo = rules.read_update(dict(message(7, photo=[{}], caption='the bill'), update_id=2))
        self.assertEqual((photo['content'], photo['text']), ('photo', '[photo: only text is passed on for now] the bill'))
        self.assertEqual(rules.read_update(dict(message(7, 'a\x00b\x07c'), update_id=3))['text'], 'abc')

    def test_a_shared_contact_counts_only_when_it_is_the_sender_s_own(self):
        read = lambda payload: rules.contact_share(rules.read_update(dict(payload, update_id=1)))  # noqa: E731
        self.assertEqual(read(share(7, '+919876500001')), ('own', '919876500001'))
        self.assertEqual(read(share(7, '919876500001')), ('own', '919876500001'))
        self.assertEqual(read(share(7, '919876500001', of=8)), ('other', None), 'someone else\'s contact')
        typed = message(7, contact={'phone_number': '919876500001', 'first_name': 'A friend'})   # no user id at all
        self.assertEqual(read(typed), ('other', None))
        self.assertEqual(read(share(7, '12')), ('other', None))
        self.assertEqual(read(share(7, True, of=True)), ('other', None))
        self.assertIsNone(read(message(7, 'hello')))

    def test_numbers_are_compared_whole_never_by_their_ending(self):
        full = rules.full_number
        self.assertEqual(full('98765 00001', 91), '919876500001')
        self.assertEqual(full('09876500001', 91), '919876500001')
        self.assertEqual(full('+91 98765-00001', 91), '919876500001')
        self.assertEqual(full('0091 9876500001', 91), '919876500001')
        self.assertNotEqual(full('+44 9876500001', 91), '919876500001', 'another country, the same ending')
        self.assertIsNone(full('12345', 91))
        self.assertIsNone(full('', 91))

    def test_what_the_comparison_found(self):
        self.assertEqual(rules.match_state([('Supplier', 'S1')])[0], rules.MATCHED)
        self.assertEqual(rules.match_state([('Supplier', 'S1'), ('Supplier', 'S1')])[0], rules.MATCHED)
        self.assertEqual(rules.match_state([('Supplier', 'S1'), ('Customer', 'C1')])[0], rules.MATCHED)
        self.assertEqual(rules.match_state([('Supplier', 'S1'), ('Supplier', 'S2')])[0], rules.DUPLICATE)
        self.assertEqual(rules.match_state([])[0], rules.NO_MATCH)
        self.assertEqual(rules.match_state([('Lead', 'L1')])[0], rules.NO_MATCH)
        self.assertEqual(rules.match_state([('Supplier', 'S1')], other_account=True)[0], rules.OTHER_ACCOUNT)

    def test_where_a_message_lands(self):
        desk = {'name': 'DESK', 'label': 'Front desk'}
        one = [{'name': 'PUR', 'label': 'Purchase'}]
        two = one + [{'name': 'ACC', 'label': 'Accounts'}]
        land = rules.landing
        self.assertEqual(land('HR', rules.NO_MATCH, [], None, desk), (rules.LAND_REPLY, 'HR'), 'a reply wins')
        self.assertEqual(land(None, rules.MATCHED, one, None, desk), (rules.LAND_ONE, 'PUR'))
        self.assertEqual(land(None, rules.MATCHED, two, None, desk), (rules.LAND_MENU, None))
        self.assertEqual(land(None, rules.MATCHED, two, 'ACC', desk), (rules.LAND_CHOSEN, 'ACC'))
        self.assertEqual(land(None, rules.MATCHED, two, 'HR', desk), (rules.LAND_MENU, None),
                         'a choice that is no longer allowed does not count')
        self.assertEqual(land(None, rules.MATCHED, [], None, desk), (rules.LAND_FRONT, 'DESK'))
        for doubt in (rules.NO_MATCH, rules.DUPLICATE, rules.OTHER_ACCOUNT, None, ''):
            self.assertEqual(land(None, doubt, two, 'ACC', desk), (rules.LAND_FRONT, 'DESK'), doubt)
        self.assertEqual(land(None, rules.NO_MATCH, [], None, None), (rules.LAND_NOWHERE, None))

    def test_only_the_departments_the_admin_allows_for_the_kind_of_contact(self):
        all_rooms = [{'name': 'PUR', 'label': 'Purchase', 'enabled': True, 'front_desk': False},
                     {'name': 'ACC', 'label': 'Accounts', 'enabled': True, 'front_desk': False},
                     {'name': 'OLD', 'label': 'Old', 'enabled': False, 'front_desk': False},
                     {'name': 'DESK', 'label': 'Front desk', 'enabled': True, 'front_desk': True}]
        routes = [{'contact_type': 'Supplier', 'room': name} for name in ('PUR', 'OLD', 'DESK')]
        routes.append({'contact_type': 'Customer', 'room': 'ACC'})
        names = lambda kinds: [r['name'] for r in rules.allowed_rooms(kinds, routes, all_rooms)]  # noqa: E731
        self.assertEqual(names({'Supplier'}), ['PUR'])
        self.assertEqual(names({'Supplier', 'Customer'}), ['ACC', 'PUR'])
        self.assertEqual(names(set()), [])
        self.assertEqual(rules.front_desk(all_rooms)['name'], 'DESK')

    def test_who_belongs_in_a_room(self):
        rows = [{'name': f'r{i}', 'user': f'u{i}', 'department_when_added': 'Purchase'} for i in range(5)]
        good = {'enabled': True, 'chat_name': 'asha.d', 'project_staff': False, 'department': 'Purchase'}
        people = {'u0': good, 'u1': dict(good, enabled=False), 'u2': dict(good, project_staff=True),
                  'u3': dict(good, department='Stores'), 'u4': dict(good, chat_name=None)}
        names, dropped, waiting = rules.wanted_members(rows, people)
        self.assertEqual(names, ['asha.d'])
        self.assertEqual(dropped, [('r1', rules.LEFT), ('r2', rules.PROJECT_STAFF), ('r3', rules.DEPARTMENT_CHANGED)])
        self.assertEqual(waiting, ['u4'])
        self.assertEqual(rules.member_problem(True, True, False)[1], 'project_staff')
        self.assertEqual(rules.member_problem(False, False, False)[1], 'member_user_invalid')
        self.assertEqual(rules.member_problem(True, False, True)[1], 'member_duplicate')
        self.assertIsNone(rules.member_problem(True, False, False))

    def test_what_a_member_typed_is_told_apart(self):
        event = lambda content, sender='@asha.d:' + SERVER: {'type': 'm.room.message', 'sender': sender,  # noqa: E731
                                                              'event_id': '$1', 'content': content}
        read = lambda *a: rules.room_event(event(*a), BOT)  # noqa: E731
        self.assertEqual(read(rules.thread_content('hello', '$root'))['how'], 'thread')
        self.assertEqual(read({'msgtype': 'm.text', 'body': 'hello'})['how'], 'loose')
        edit = {'msgtype': 'm.text', 'body': '* hi', 'm.new_content': {'body': 'hi'},
                'm.relates_to': {'rel_type': 'm.replace', 'event_id': '$1'}}
        self.assertEqual(read(edit)['how'], 'edit')
        self.assertFalse(read({'msgtype': 'm.image', 'body': 'a.png'})['text_message'])
        self.assertIsNone(read({'msgtype': 'm.text', 'body': 'x'}, BOT), 'the bot\'s own words are not a message')
        self.assertIsNone(read({}), 'a removed message')
        self.assertEqual(rules.chat_name_of('@asha.d:' + SERVER, SERVER), 'asha.d')
        self.assertIsNone(rules.chat_name_of('@asha.d:elsewhere.example', SERVER))

    def test_the_outsider_gets_the_department_s_name_and_no_other(self):
        self.assertEqual(rules.outgoing('Purchase', ' The order is ready. ', 100), 'Purchase: The order is ready.')
        for wrong, code in (('', 'text_empty'), ('x' * 101, 'text_too_long')):
            with self.assertRaises(rules.OutsideChatError) as caught:
                rules.outgoing('Purchase', wrong, 100)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaises(rules.OutsideChatError):
            rules.label('  ')
        self.assertEqual(rules.label(' Accounts \n team '), 'Accounts team')


# ---------- the bot's address ----------

class Address(Site):
    def test_a_call_without_the_secret_or_with_a_wrong_one_is_refused_unread(self):
        for wrong in (None, '', 'x' * 44, SECRET[:-1], SECRET + 'x', SECRET.upper()):
            READS.clear()
            answer = hook(message(5001, 'hello'), secret=wrong)
            self.assertEqual(answer, {'ok': False, 'code': 'not_permitted'}, wrong)
            self.assertEqual(fake.local.response['http_status_code'], 403)
            self.assertEqual(READS, [], 'the body was read before the secret was checked')
        self.assertEqual(TABLES[rules.MESSAGE], {})
        self.assertEqual(TABLES[rules.CONTACT], {})
        self.assertEqual(TG[0].calls, [])
        source = (MODULE / 'telegram.py').read_text(encoding='utf-8')
        self.assertIn('hmac.compare_digest(', source, 'the secret is compared in constant time')

    def test_wrong_secrets_that_keep_coming_are_reported_once_without_the_secret(self):
        for _ in range(4):
            hook(message(5001, 'hello'), secret='wrong-' + 'y' * 40)
        self.assertEqual(ALERTS, [])
        for _ in range(3):
            hook(message(5001, 'hello'), secret='wrong-' + 'y' * 40)
        self.assertEqual([(a[0], a[1], a[2]) for a in ALERTS], [('outside-chat', 'webhook-refused', 'warning')])
        self.assertNotIn('wrong-', everything_written())

    def test_the_same_answer_whether_the_bot_is_set_up_or_not(self):
        for conf in ({}, {'bot_token': TOKEN}, {'bot_token': TOKEN, 'webhook_secret': 'short'},
                     {'bot_token': 'not-a-token', 'webhook_secret': SECRET}, 'text', None):
            fake.conf['cloud_outside_chat'] = conf
            for given in (SECRET, 'short', '', None):
                self.assertEqual(hook(message(5001, 'hello'), secret=given), {'ok': False, 'code': 'not_permitted'})
        self.assertEqual(TABLES[rules.MESSAGE], {})

    def test_the_secret_and_token_may_come_from_files(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            for name, value in (('token', TOKEN), ('secret', SECRET + '\n')):
                (Path(folder) / name).write_text(value, encoding='utf-8', newline='')
            fake.conf['cloud_outside_chat'] = {'bot_token_file': str(Path(folder) / 'token'),
                                               'webhook_secret_file': str(Path(folder) / 'secret')}
            self.assertEqual(hook(message(5001, 'hello')), {'ok': True})
            fake.conf['cloud_outside_chat'] = {'bot_token_file': str(Path(folder) / 'missing'),
                                               'webhook_secret_file': str(Path(folder) / 'secret')}
            self.assertEqual(hook(message(5001, 'hello'))['code'], 'not_permitted')

    def test_switched_off_nothing_works_and_off_is_the_default(self):
        for features in ({}, {'outside_chat': False}, {'outside_chat': 'yes'}, {'outside_chat': 1}, None):
            fake.conf['cloud_features'] = features
            self.assertEqual(hook(message(5001, 'hello')), {'ok': False, 'code': 'not_available'}, features)
            self.assertIsNone(rooms.sync())
            self.assertIsNone(rooms.pull())
            self.assertEqual(service.flush(), 0)
            self.refused('not_available', service.connect)
        self.assertEqual(TABLES[rules.MESSAGE], {})
        self.assertEqual(TG[0].calls, [])
        # The app's hooks load this module's fragment only where the switch is true.
        text = (APP / 'hooks.py').read_text(encoding='utf-8')
        tree = ast.parse(text)
        scope = {}
        exec(ast.unparse(next(n for n in tree.body if isinstance(n, ast.Assign)
                              and getattr(n.targets[0], 'id', '') == '_OFF_UNLESS_ON')), scope)
        exec(ast.unparse(next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_feature_enabled')),
             scope)
        enabled = scope['_feature_enabled']
        self.assertFalse(enabled('outside_chat', {}))
        self.assertFalse(enabled('outside_chat', {'outside_chat': False}))
        self.assertTrue(enabled('outside_chat', {'outside_chat': True}))
        self.assertTrue(enabled('phone_app', {}), 'the other features stay on unless switched off')
        loop = next(n for n in tree.body if isinstance(n, ast.For) and getattr(n.target, 'id', '') == '_feature')
        self.assertIn('outside_chat', ast.literal_eval(loop.iter))
        self.assertIn('_feature_enabled(_feature, _configured)', ast.unparse(loop.body[0]))
        from erpnext_drive_integrations.outside_chat import hooks as fragment
        for methods in list(fragment.scheduler_events['cron'].values()) + [fragment.scheduler_events['hourly']]:
            for method in methods:
                module, name = method.rsplit('.', 1)
                self.assertTrue(callable(getattr(sys.modules[module], name)), method)
        self.assertIn('Outside Chat', (APP / 'modules.txt').read_text(encoding='utf-8').split('\n'))

    def test_what_is_not_for_us_is_ignored_and_one_update_is_saved_once(self):
        self.assertEqual(hook({}, raw='not json'), {'ok': True, 'ignored': True})
        group = message(5001, 'hello')
        group['message']['chat'] = {'id': -5, 'type': 'supergroup'}
        self.assertEqual(hook(group), {'ok': True, 'ignored': True})
        self.assertEqual(hook({}, raw=b'x' * (rules.BODY_MAX + 1))['code'], 'too_large')
        self.assertEqual(TABLES[rules.MESSAGE], {})
        once = dict(message(5001, 'hello'), update_id=4242)
        self.assertEqual(hook(once), {'ok': True})
        self.assertEqual(hook(once), {'ok': True, 'repeated': True}, 'Telegram sends an update again after a failure')
        self.assertEqual(len(log(direction='In')), 1)

    def test_the_call_limit_is_the_admin_s_setting_and_one_sender_cannot_flood(self):
        self.assertIn((60, api._limit), [(kw['seconds'], kw['limit']) for kw in LIMITS])
        self.assertEqual(api._limit(), 600)
        SINGLES[rules.SETTINGS_DOCTYPE] = {'webhook_calls_per_minute': 90, 'inbound_per_sender_minute': 5}
        self.assertEqual(api._limit(), 90)
        with mock.patch('time.time', lambda: 1796464800.0):
            answers = [hook(message(5001, f'hello {i}')) for i in range(8)]
        self.assertEqual(answers[:5], [{'ok': True}] * 5)
        self.assertEqual(answers[5:], [{'ok': True, 'ignored': True}] * 3)
        self.assertEqual(len(log(direction='In')), 5, 'messages above the limit are not saved')
        self.assertEqual([p['text'] for p in TG[0].sent(5001)].count(rules.TOO_MANY), 1, 'told once')
        self.assertEqual([a[1] for a in ALERTS], ['inbound-flood'])

    def test_a_failure_while_saving_is_logged_without_the_message_and_telegram_tries_again(self):
        with mock.patch.object(service, '_contact', side_effect=RuntimeError('a private message text')):
            answer = hook(message(5001, 'a private message text'))
        self.assertEqual(answer, {'ok': False, 'code': 'failed'})
        self.assertEqual(fake.local.response['http_status_code'], 500)
        self.assertEqual(LOGGED, [((), {'title': 'Outside chat: an update could not be saved',
                                        'message': 'RuntimeError'})])

    def test_a_test_site_hears_and_writes_only_to_its_enrolled_recipients(self):
        fake.conf['cloud_outside_chat']['test_recipients'] = [5001]
        self.assertEqual(hook(message(5002, 'hello')), {'ok': True, 'ignored': True})
        self.assertEqual(hook(message(5001, 'hello')), {'ok': True})
        self.assertEqual({p['chat_id'] for p in TG[0].sent()}, {5001})
        with self.assertRaises(telegram.TelegramError) as caught:
            telegram.send_message(5002, 'hello')
        self.assertEqual(caught.exception.code, 'not_test_recipient')
        fake.conf['cloud_outside_chat']['test_recipients'] = 'everyone'
        self.assertFalse(telegram.may_reach(5001), 'a list that cannot be read lets nobody through')


# ---------- first contact ----------

class FirstContact(Site):
    def test_an_unknown_sender_is_asked_for_their_number_and_nothing_is_passed_on(self):
        hook(message(5001, 'Where is my payment?'))
        sent = TG[0].sent(5001)
        self.assertEqual([p['text'] for p in sent], [rules.ASK_NUMBER])
        self.assertEqual(sent[0]['reply_markup']['keyboard'][0][0], {'text': rules.SHARE_BUTTON, 'request_contact': True})
        self.assertEqual(contact_of(5001)['state'], rules.UNKNOWN)
        kept = log(direction='In')
        self.assertEqual([(r['text'], r['delivery'], r['room']) for r in kept],
                         [('Where is my payment?', rules.KEPT, None)])
        self.assertEqual(TABLES[rules.THREAD], {})
        for room in CHAT[0].rooms.values():
            self.assertEqual(room['events'], [], 'an unverified sender reached a room')

    def test_someone_else_s_number_is_refused_and_not_kept(self):
        hook(message(5001, '/start'))
        hook(share(5001, '+919876500001', of=5999))
        hook(message(5001, contact={'phone_number': '+919876500001', 'first_name': 'Typed by hand'}))
        self.assertEqual(contact_of(5001)['state'], rules.UNKNOWN)
        self.assertIsNone(contact_of(5001).get('number'))
        self.assertEqual([p['text'] for p in TG[0].sent(5001)][-2:], [rules.SHARE_REFUSED] * 2)
        self.assertNotIn('9876500001', json.dumps(TABLES[rules.MESSAGE], default=str) +
                         json.dumps(TABLES[rules.CONTACT], default=str), 'the other person\'s number was written down')
        self.assertEqual([r['kind'] for r in log(direction='In')][-2:], [rules.KIND_SHARE] * 2)
        hook(message(5001, 'hello'))
        self.assertEqual(TABLES[rules.THREAD], {}, 'still unknown: nothing lands anywhere')

    def test_their_own_number_is_verified_and_matched_wherever_erpnext_keeps_it(self):
        verified(5001, '+919876500001')    # on the supplier itself, written without a country code
        verified(5002, '919876500002')     # on a contact's phone row, linked to the supplier
        verified(5003, '+919876500003')    # on the customer, written with a leading 0
        for sender, number, parties in ((5001, '919876500001', [['Supplier', 'SUP-1']]),
                                        (5002, '919876500002', [['Supplier', 'SUP-2']]),
                                        (5003, '919876500003', [['Customer', 'CUS-3']])):
            row = contact_of(sender)
            self.assertEqual((row['state'], row['number'], row['match_state'], json.loads(row['parties'])),
                             (rules.VERIFIED, number, rules.MATCHED, parties))
        self.assertEqual(TG[0].sent(5001)[-1]['text'], 'You are writing to Purchase. Send your message here.')
        self.assertEqual(TG[0].sent(5003)[-1]['text'], 'You are writing to Accounts. Send your message here.')

    def test_a_second_share_changes_nothing_and_another_number_is_for_a_person_to_check(self):
        verified(5001, '+919876500001')
        hook(share(5001, '+919876500001'))
        self.assertEqual(TG[0].sent(5001)[-1]['text'], rules.SHARE_AGAIN)
        hook(share(5001, '+919876500003'))
        self.assertEqual(contact_of(5001)['number'], '919876500001', 'the number on record was replaced')
        self.assertEqual(TG[0].sent(5001)[-1]['text'], rules.NUMBER_ON_RECORD)
        self.assertEqual([a[1] for a in ALERTS], ['number-change-' + contact_of(5001)['name']])

    def test_an_outsider_s_record_and_thread_are_written_only_by_the_service(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        for doctype in (rules.CONTACT, rules.THREAD):
            name = next(iter(TABLES[doctype]))
            doc = fake.get_doc(doctype, name)
            self.refused('service_only', doc.save, fake.PermissionError)
            self.refused('kept_record', doc.delete, fake.PermissionError)
            self.refused('service_only', lambda d=doctype: fake.get_doc({'doctype': d}).insert(), fake.PermissionError)


# ---------- where a message lands ----------

class Landing(Site):
    def lands(self, sender, text, room, **more):
        before = len(CHAT[0].room(room_id(room))['events'])
        hook(message(sender, text, **more))
        thread = thread_of(sender, room)
        self.assertIsNotNone(thread, f'no thread in {room}')
        texts = CHAT[0].thread_texts(room_id(room), thread['root_event'])
        self.assertEqual(texts[-1], (BOT, text))
        self.assertGreater(len(CHAT[0].room(room_id(room))['events']), before)
        row = log(direction='In', text=text)[-1]
        self.assertEqual((row['room'], row['thread'], row['delivery']), (room, thread['name'], rules.DELIVERED))
        return thread

    def nothing_in(self, *names):
        for name in names:
            self.assertEqual(CHAT[0].room(room_id(name))['events'], [], name)

    def test_a_known_contact_with_one_relationship_goes_to_its_department(self):
        verified(5001, '+919876500001')
        thread = self.lands(5001, 'When is the delivery?', 'PUR')
        first = CHAT[0].thread_texts(room_id('PUR'))[0][1]
        self.assertEqual(first, 'Ravi · +919876500001 · Supplier SUP-1', 'the members see who is writing')
        again = self.lands(5001, 'And the invoice?', 'PUR')
        self.assertEqual(again['name'], thread['name'], 'one permanent thread per outsider and department')
        self.assertEqual(len(TABLES[rules.THREAD]), 1)
        self.assertEqual(thread_of(5001, 'PUR')['waiting_since'], NOW[0], 'waiting for an answer since the first one')
        self.nothing_in('ACC', 'HR', 'DESK')

    def test_an_unknown_number_goes_to_the_front_desk(self):
        verified(5010, '+919876509999')
        self.assertEqual(contact_of(5010)['match_state'], rules.NO_MATCH)
        self.assertEqual(TG[0].sent(5010)[-1]['text'], 'Thank you. Front desk will answer you here.')
        self.lands(5010, 'I want to become a supplier', 'DESK')
        self.assertIn('no supplier or customer has this number', CHAT[0].thread_texts(room_id('DESK'))[0][1])
        self.nothing_in('PUR', 'ACC', 'HR')

    def test_a_number_the_admin_has_since_put_on_a_supplier_lands_there_by_itself(self):
        verified(5010, '+919876509999')
        self.lands(5010, 'I am your new supplier', 'DESK')
        TABLES['Supplier']['SUP-9'] = {'name': 'SUP-9', 'mobile_no': '+91 98765 09999', 'disabled': 0}
        self.lands(5010, 'Is my record ready?', 'PUR')
        self.assertEqual(contact_of(5010)['match_state'], rules.MATCHED)
        # A matched contact is not looked up at every message; `/start` does it again.
        TABLES['Supplier']['SUP-9']['disabled'] = 1
        self.lands(5010, 'Still here', 'PUR')
        hook(message(5010, '/start'))
        self.lands(5010, 'After the supplier was disabled', 'DESK')

    def test_a_number_two_suppliers_hold_goes_to_the_front_desk(self):
        verified(5005, '+919876500005')
        self.assertEqual(contact_of(5005)['match_state'], rules.DUPLICATE)
        self.lands(5005, 'About my order', 'DESK')
        self.assertIn('several records have this number: Supplier SUP-5A, Supplier SUP-5B',
                      CHAT[0].thread_texts(room_id('DESK'))[0][1])
        self.nothing_in('PUR')

    def test_a_disabled_party_does_not_count(self):
        verified(5006, '+919876500006')
        self.assertEqual(contact_of(5006)['match_state'], rules.NO_MATCH)
        self.lands(5006, 'hello', 'DESK')

    def test_a_number_another_telegram_account_verified_before_is_a_doubt(self):
        verified(5001, '+919876500001')
        verified(5021, '+919876500001')
        self.assertEqual(contact_of(5021)['match_state'], rules.OTHER_ACCOUNT)
        self.lands(5021, 'It is me again, from a new phone', 'DESK')
        self.assertIn('another Telegram account verified this number before', CHAT[0].thread_texts(room_id('DESK'))[0][1])
        self.assertIsNone(thread_of(5021, 'PUR'), 'the histories were joined by themselves')

    def test_a_kind_of_contact_with_no_allowed_department_goes_to_the_front_desk(self):
        TABLES[rules.ROUTE].clear()
        verified(5001, '+919876500001')
        self.lands(5001, 'hello', 'DESK')

    def test_several_relationships_get_a_menu_of_only_the_allowed_departments(self):
        verified(5004, '+919876500004')
        menu = TG[0].sent(5004)[-1]
        self.assertEqual(menu['text'], rules.MENU)
        buttons = [row[0] for row in menu['reply_markup']['inline_keyboard']]
        self.assertEqual(buttons, [{'text': 'Accounts', 'callback_data': 'room:ACC'},
                                   {'text': 'Purchase', 'callback_data': 'room:PUR'}], 'HR and the front desk are not offered')
        hook(message(5004, 'About the March invoice'))
        self.assertEqual(log(direction='In', text='About the March invoice')[0]['delivery'], rules.HELD)
        self.nothing_in('PUR', 'ACC', 'HR', 'DESK')
        # A button for a department this contact may not reach is refused, whatever the app sends.
        for data in ('room:HR', 'room:DESK', 'room:', 'room:nowhere', 'HR'):
            hook(press(5004, data))
            self.assertEqual(TG[0].sent(5004)[-1]['text'], rules.CHOICE_REFUSED, data)
        self.nothing_in('PUR', 'ACC', 'HR', 'DESK')
        hook(press(5004, 'room:ACC'))
        self.assertEqual(TG[0].sent(5004)[-1]['text'], 'You are writing to Accounts. Send your message here.')
        self.assertIn(('answerCallbackQuery', {'callback_query_id': 'cb-1'}), TG[0].calls)
        thread = thread_of(5004, 'ACC')
        self.assertEqual(CHAT[0].thread_texts(room_id('ACC'), thread['root_event'])[-1], (BOT, 'About the March invoice'),
                         'the message that waited for the choice')
        self.lands(5004, 'And one more thing', 'ACC')
        self.nothing_in('PUR', 'HR', 'DESK')
        # The choice lasts for the admin's number of hours from the last message; then the menu is shown again.
        NOW[0] += timedelta(hours=12, minutes=1)
        hook(message(5004, 'Much later'))
        self.assertEqual(TG[0].sent(5004)[-1]['text'], rules.MENU)
        self.assertEqual(log(direction='In', text='Much later')[0]['delivery'], rules.HELD)
        hook(press(5004, 'room:PUR'))
        self.assertEqual(CHAT[0].thread_texts(room_id('PUR'))[-1], (BOT, 'Much later'))
        self.assertEqual(len([t for t in TABLES[rules.THREAD].values() if t['outsider'] == contact_of(5004)['name']]), 2,
                         'someone dealing with two departments has one thread in each')

    def test_a_stranger_cannot_use_a_menu_button(self):
        hook(message(5030, '/start'))
        hook(press(5030, 'room:PUR'))
        verified(5010, '+919876509999')
        hook(press(5010, 'room:PUR'))
        self.assertEqual(TABLES[rules.THREAD][next(iter(TABLES[rules.THREAD]))]['room'], 'DESK')
        self.assertIsNone(thread_of(5010, 'PUR'))
        self.nothing_in('PUR')

    def test_a_reply_about_a_record_s_alert_goes_to_the_department_that_owns_the_record(self):
        verified(5001, '+919876500001')        # a supplier: routed to Purchase only
        contact = fake.get_doc(rules.CONTACT, contact_of(5001)['name'])
        alert = service.send_text(contact, 'HR: Please confirm your joining date.', room='HR', kind=rules.KIND_ALERT,
                                  reference_doctype='Job Offer', reference_name='JO-0001', triggered_by=ADMIN)
        service.flush()
        sent_id = TABLES[rules.MESSAGE][alert.name]['telegram_message_id']
        self.assertTrue(sent_id)
        self.lands(5001, 'Yes, the 12th.', 'HR', reply_to=int(sent_id))
        self.lands(5001, 'A new question, not a reply', 'PUR')
        # A reply to the bot's own words (no department) or to an unknown message lands by the other rules.
        welcome = next(r for r in log(direction='Out', kind=rules.KIND_BOT) if r['telegram_message_id'])
        self.lands(5001, 'Replying to the welcome', 'PUR', reply_to=int(welcome['telegram_message_id']))
        self.lands(5001, 'Replying to nothing we sent', 'PUR', reply_to=123456)
        # A reply by a doubtful contact still reaches the department that wrote to them.
        verified(5010, '+919876509999')
        other = service.send_text(fake.get_doc(rules.CONTACT, contact_of(5010)['name']), 'Accounts: Your form is here.',
                                  room='ACC', kind=rules.KIND_ALERT)
        service.flush()
        self.lands(5010, 'Got it', 'ACC', reply_to=int(TABLES[rules.MESSAGE][other.name]['telegram_message_id']))

    def test_without_a_front_desk_the_message_is_kept_and_the_admin_is_told(self):
        TABLES[rules.ROOM]['DESK']['enabled'] = 0
        verified(5010, '+919876509999')
        hook(message(5010, 'Anyone there?'))
        row = log(direction='In', text='Anyone there?')[0]
        self.assertEqual((row['delivery'], row['failure'], row['room']), (rules.KEPT, 'no_front_desk', None))
        self.assertEqual(TG[0].sent(5010)[-1]['text'], rules.UNAVAILABLE)
        self.assertIn(('outside-chat', 'no-front-desk', 'critical'), [(a[0], a[1], a[2]) for a in ALERTS])
        self.nothing_in('PUR', 'ACC', 'HR')

    def test_the_chat_server_being_away_loses_nothing(self):
        verified(5001, '+919876500001')
        CHAT[0].down = True
        hook(message(5001, 'Sent while chat was away'))
        row = log(direction='In', text='Sent while chat was away')[0]
        self.assertEqual((row['delivery'], row['failure'], row['tries']), (rules.WAITING, 'chat_failed', 1))
        CHAT[0].down = False
        service.heal()
        self.assertEqual(CHAT[0].thread_texts(room_id('PUR'))[-1], (BOT, 'Sent while chat was away'))
        service.heal()
        self.assertEqual([t for t in CHAT[0].thread_texts(room_id('PUR')) if t[1] == 'Sent while chat was away'],
                         [(BOT, 'Sent while chat was away')], 'passed on twice')
        # Away for longer than the tries allow: marked, and the admin is told that an outsider waits unseen.
        CHAT[0].down = True
        hook(message(5001, 'Sent into a long outage'))
        for _ in range(6):
            next_minute()
            service.heal()
        row = log(direction='In', text='Sent into a long outage')[0]
        self.assertEqual((row['delivery'], row['tries']), (rules.FAILED, 5))
        self.assertIn(('outside-chat', 'not-shown-pur', 'critical'), [(a[0], a[1], a[2]) for a in ALERTS])
        self.assertNotIn('Sent into a long outage', json.dumps(ALERTS), 'an alert carries a message')


# ---------- the outside rooms ----------

class Rooms(Site):
    def members(self, room):
        """The people in a room, without the bot."""
        return sorted(who for who in CHAT[0].room(room_id(room))['members'] if who != BOT)

    def write(self, room, who, text, sender=None, content=None, root='thread'):
        """A person types in the outside room; then the minute's run reads it."""
        thread = sender and thread_of(sender, room)
        body = content or (rules.thread_content(text, thread['root_event']) if thread and root == 'thread'
                           else {'msgtype': 'm.text', 'body': text})
        event = CHAT[0].say(room_id(room), '@%s:%s' % (who, SERVER), body)
        rooms.pull()
        return event

    def test_a_silent_room_keeps_no_other_back_and_a_silent_server_costs_one_wait_a_run(self):
        every = [room['name'] for room in service.rooms_list()]
        for silent in ([every[0]], [every[1], every[2]], every[:-1], every):
            asked = []

            def read(chat, room, *_):
                asked[-1].append(room['name'])
                if room['name'] in silent:
                    raise ChatError('no answer')

            with mock.patch.object(rooms, '_pull_room', read):
                for _ in range(len(every) + 1):
                    asked.append([])
                    rooms.pull()
            for run in asked:
                self.assertLessEqual(len(set(run) & set(silent)), 1, (silent, asked))
            self.assertEqual({name for run in asked for name in run}, set(every), (silent, asked))
            if len(silent) == 1:
                self.assertEqual(set(asked[0]) | set(asked[1]), set(every), 'the second run reads what the first did not')

    def test_the_run_after_one_that_took_too_long_begins_after_the_room_it_stopped_at(self):
        asked = []

        def read(chat, room, *_):
            asked.append(room['name'])
            raise TooLong('the job ran too long')

        with mock.patch.object(rooms, '_pull_room', read):
            for _ in range(3):
                with self.assertRaises(TooLong):
                    rooms.pull()
        self.assertEqual(asked, [room['name'] for room in service.rooms_list()][:3])

    def test_a_chat_server_that_does_not_answer_is_asked_once_in_a_run_a_room_it_refuses_stops_no_other(self):
        for status, all_asked in ((None, False), (403, True)):
            asked = []

            def no(chat, room, *_):
                asked.append(room['name'])
                raise ChatError('no', status)

            with mock.patch.object(rooms, '_pull_room', no):
                self.assertEqual(rooms.pull()['failed'], len(asked))
            self.assertEqual(len(asked) > 1, all_asked, asked)

    def test_each_room_is_made_for_its_listed_members_and_says_what_it_is(self):
        self.assertEqual(self.members('PUR'), ['@asha.d:' + SERVER])
        self.assertEqual(self.members('ACC'), ['@ben.k:' + SERVER])
        self.assertEqual(self.members('DESK'), ['@fay.r:' + SERVER])
        self.assertEqual(self.members('HR'), [], 'nobody is added from a designation or a department')
        room = CHAT[0].room('#outside-pur:' + SERVER)
        self.assertEqual(room['name'], 'Purchase (outside)')
        self.assertIn('sent to the outsider', room['topic'])
        self.assertEqual((room['levels']['invite'], room['levels']['kick'], room['levels']['state_default']),
                         (100, 100, 100), 'only the bot invites, removes or changes the room')
        self.assertIs(room['federate'], False)
        self.assertEqual(TABLES[rules.ROOM]['PUR']['pull_position'], '0')
        configure = (ROOT / 'integrations/chat/configure.py').read_text(encoding='utf-8')
        self.assertIn('|outside)-.*:', configure, 'the chat server keeps the outside addresses for the bot')
        self.assertTrue(rules.alias('PUR').startswith('outside-'))

    def test_project_staff_and_people_without_a_login_cannot_be_put_on_a_list(self):
        add = lambda who, room='PUR': by_hand({'doctype': rules.MEMBER, 'room': room, 'user': who, 'enabled': 1})  # noqa: E731
        self.refused('project_staff', lambda: add(SAM))
        TABLES['Field Site Member'].clear()
        TABLES['Field Worker Assignment']['a1'] = {'name': 'a1', 'employee': 'EMP-' + SAM, 'site': 'SITE-1'}
        self.refused('project_staff', lambda: add(SAM), )
        TABLES['User'][BEN]['enabled'] = 0
        self.refused('member_user_invalid', lambda: add(BEN))
        self.refused('member_user_invalid', lambda: add('nobody@example.com'))
        self.refused('member_user_invalid', lambda: add('Administrator'))
        self.refused('member_duplicate', lambda: add(ASHA))
        self.refused('member_user_invalid', lambda: add(FAY, room='NOWHERE'))
        self.assertEqual(len(TABLES[rules.MEMBER]), 3)
        self.assertEqual(self.members('PUR'), ['@asha.d:' + SERVER])

    def test_a_new_member_is_put_in_at_once_and_one_taken_off_is_taken_out(self):
        by_hand({'doctype': rules.MEMBER, 'room': 'PUR', 'user': FAY, 'enabled': 1})
        self.assertEqual([j[0] for j in JOBS], [service.SYNC_JOB], 'the rooms follow the list after the save')
        run_jobs()
        self.assertEqual(self.members('PUR'), ['@asha.d:' + SERVER, '@fay.r:' + SERVER])
        row = next(r for r in TABLES[rules.MEMBER].values() if r['user'] == FAY and r['room'] == 'PUR')
        self.assertEqual(row['department_when_added'], 'Administration - EX')
        doc = fake.get_doc(rules.MEMBER, row['name'])
        doc.enabled = 0
        doc.removed_reason = 'typed by hand'
        doc.save()
        run_jobs()
        self.assertEqual(self.members('PUR'), ['@asha.d:' + SERVER])
        self.assertIsNone(TABLES[rules.MEMBER][row['name']]['removed_reason'], 'the service\'s fields were set by hand')
        self.refused('kept_record', fake.get_doc(rules.MEMBER, row['name']).delete, fake.PermissionError)

    def test_someone_who_got_in_by_another_route_is_removed_and_reported(self):
        CHAT[0].room(room_id('PUR'))['members']['@ben.k:' + SERVER] = 'join'    # not on Purchase's list
        CHAT[0].room(room_id('PUR'))['members']['@sam.p:' + SERVER] = 'join'    # project staff
        done = rooms.sync()
        self.assertEqual(self.members('PUR'), ['@asha.d:' + SERVER])
        self.assertEqual((done['removed'], done['intruders']), (2, 2))
        found = [a for a in ALERTS if a[1] == 'intruder-pur']
        self.assertEqual([(a[0], a[2], a[3]) for a in found], [('outside-chat', 'critical', 'open')])
        self.assertIn('2 chat account(s) not on the room\'s member list', found[0][4])

    def test_a_member_who_joins_a_project_leaves_or_changes_department_is_taken_off(self):
        by_hand({'doctype': rules.MEMBER, 'room': 'PUR', 'user': FAY, 'enabled': 1})
        by_hand({'doctype': rules.MEMBER, 'room': 'PUR', 'user': BEN, 'enabled': 1})
        run_jobs()
        self.assertEqual(len(self.members('PUR')), 3)
        TABLES['Field Site Member']['m2'] = {'name': 'm2', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': ASHA, 'enabled': 1}          # Asha moves to a project
        TABLES['User'][FAY]['enabled'] = 0                                        # Fay leaves
        TABLES['Employee']['EMP-' + BEN]['department'] = 'Stores - EX'            # Ben changes department
        ALERTS.clear()
        done = rooms.sync()
        self.assertEqual(self.members('PUR'), [])
        self.assertEqual(done['intruders'], 0, 'a former member is not "another route"')
        reasons = {r['user']: (r['enabled'], r['removed_reason']) for r in TABLES[rules.MEMBER].values()
                   if r['room'] == 'PUR'}
        self.assertEqual(reasons, {ASHA: (0, rules.PROJECT_STAFF), FAY: (0, rules.LEFT),
                                   BEN: (0, rules.DEPARTMENT_CHANGED)})
        self.assertEqual(self.members('ACC'), [], "he left his old department's outside room too")
        self.assertEqual(self.members('DESK'), [])
        self.assertEqual(len([a for a in ALERTS if a[1].startswith('member-')]), 5, 'each one is reported to the admin')

    def test_a_room_address_someone_else_made_is_never_used(self):
        by_hand({'doctype': rules.ROOM, 'name': 'LEGAL', 'label': 'Legal', 'department': 'Legal - EX', 'enabled': 1})
        CHAT[0].aliases['#outside-legal:' + SERVER] = '!x:' + SERVER
        CHAT[0].rooms['!x:' + SERVER] = {'name': 'Legal (outside)', 'creator': '@ben.k:' + SERVER, 'events': [],
                                         'members': {'@ben.k:' + SERVER: 'join'}, 'kicked': []}
        JOBS.clear()
        done = rooms.sync()
        self.assertEqual(done['failed'], 1)
        self.assertIsNone(TABLES[rules.ROOM]['LEGAL'].get('matrix_room_id'))
        self.assertIn('room-not-ours-legal', [a[1] for a in ALERTS])

    def test_the_admin_s_room_record_is_checked(self):
        new = lambda **v: by_hand(dict({'doctype': rules.ROOM, 'enabled': 1}, **v))  # noqa: E731
        self.refused('room_label_needed', lambda: new(label=' ', department='Legal - EX'))
        self.refused('room_department_needed', lambda: new(label='Legal'))
        self.refused('department_taken', lambda: new(label='Buying', department=PURCHASE))
        self.refused('front_desk_exists', lambda: new(label='Reception', front_desk=1))
        self.refused('route_invalid', lambda: by_hand({'doctype': rules.ROUTE, 'contact_type': 'Supplier', 'room': 'DESK'}))
        self.refused('route_invalid', lambda: by_hand({'doctype': rules.ROUTE, 'contact_type': 'Lead', 'room': 'PUR'}))
        self.refused('route_duplicate', lambda: by_hand({'doctype': rules.ROUTE, 'contact_type': 'Supplier', 'room': 'PUR'}))
        doc = fake.get_doc(rules.ROOM, 'PUR')
        doc.matrix_room_id = '!another:' + SERVER
        doc.label = 'Buying'
        doc.save()
        self.assertEqual(TABLES[rules.ROOM]['PUR']['matrix_room_id'], room_id('PUR'), 'pointed at another room by hand')
        self.assertTrue(room_id('PUR').startswith('!r'))
        run_jobs()
        self.assertEqual(CHAT[0].room(room_id('PUR'))['name'], 'Buying (outside)')
        self.refused('kept_record', fake.get_doc(rules.ROOM, 'PUR').delete, fake.PermissionError)

    def test_a_member_s_message_in_the_thread_reaches_the_outsider_under_the_department_s_name(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'When is the delivery?'))
        TG[0].calls.clear()
        event = self.write('PUR', 'asha.d', 'On Monday. Regards', sender=5001)
        self.assertEqual(TG[0].sent(5001), [{'chat_id': 5001, 'text': 'Purchase: On Monday. Regards',
                                             'disable_web_page_preview': True}])
        for hidden in ('asha', 'Asha', ASHA, 'EMP-'):
            self.assertNotIn(hidden, json.dumps(TG[0].calls), 'the outsider is shown who wrote')
        row = log(direction='Out', kind=rules.KIND_MESSAGE)[0]
        self.assertEqual((row['written_by'], row['room'], row['thread'], row['matrix_event_id'], row['delivery'],
                          row['text'], row['telegram_chat_id']),
                         (ASHA, 'PUR', thread_of(5001, 'PUR')['name'], event, rules.DELIVERED,
                          'Purchase: On Monday. Regards', '5001'))
        self.assertEqual(row['at'], NOW[0])
        self.assertTrue(row['telegram_message_id'])
        self.assertIsNone(thread_of(5001, 'PUR')['waiting_since'], 'answered: the thread no longer waits')
        rooms.pull()
        rooms.pull()
        self.assertEqual(len(TG[0].sent(5001)), 1, 'sent again by a later run')
        # The outsider answers the member's message with "reply": it comes back to the same department.
        hook(message(5001, 'Thank you', reply_to=int(row['telegram_message_id'])))
        self.assertEqual(CHAT[0].thread_texts(room_id('PUR'))[-1], (BOT, 'Thank you'))

    def test_what_is_typed_outside_a_thread_or_is_not_text_is_not_sent_and_the_room_is_told(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        TG[0].calls.clear()
        said = lambda: CHAT[0].thread_texts(room_id('PUR'))[-1]  # noqa: E731
        self.write('PUR', 'asha.d', 'Is this the supplier who was late?')
        self.assertEqual(said(), (BOT, rules.NOT_IN_THREAD))
        self.write('PUR', 'asha.d', '', sender=5001, content=dict(rules.thread_content('a.png', '$unknown-thread')))
        self.assertEqual(said(), (BOT, rules.NOT_IN_THREAD))
        root = thread_of(5001, 'PUR')['root_event']
        self.write('PUR', 'asha.d', '', content=dict(rules.thread_content('a.png', root), msgtype='m.image'))
        self.assertEqual(said(), (BOT, rules.FILE_NOT_SENT), 'files are switched off here')
        self.write('PUR', 'asha.d', '', content=dict(rules.thread_content('here', root), msgtype='m.location'))
        self.assertEqual(said(), (BOT, rules.ONLY_TEXT_OUT))
        self.write('PUR', 'asha.d', '', content={'msgtype': 'm.text', 'body': '* On Tuesday', 'm.new_content': {
            'msgtype': 'm.text', 'body': 'On Tuesday'}, 'm.relates_to': {'rel_type': 'm.replace', 'event_id': '$m1'}})
        self.assertEqual(said(), (BOT, rules.CHANGE_REFUSED['edit_nothing']), 'an edit of something never sent')
        self.write('PUR', 'asha.d', 'x' * 3501, sender=5001)
        self.assertEqual(said(), (BOT, rules.TOO_LONG.format(limit=3500)))
        self.assertEqual(TG[0].calls, [], 'something that is not a message to the outsider was sent')
        self.assertEqual(log(direction='Out', kind=rules.KIND_MESSAGE), [])

    def test_a_file_in_a_thread_sends_nothing_of_ours_to_the_outsider(self):
        """The chat's files go to Drive and their message is a text with our address: exactly that message, as the business
        system writes it (`file_links/inside_rules.message`)."""
        from erpnext_drive_integrations.file_links import inside_rules
        self.assertEqual(rules.FILE_KEY, inside_rules.MESSAGE_KEY)
        link = 'FL-2026-00042'
        address = inside_rules.inside_address('https://erp.example.com', link)
        card = inside_rules.message(link, 'Drawing A-12.pdf', 2400000, 'application/pdf', '', 'This link is valid for 30 days.', address)
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        first = self.write('PUR', 'asha.d', 'On Monday.', sender=5001)
        TG[0].calls.clear()
        said = lambda: CHAT[0].thread_texts(room_id('PUR'))[-1]  # noqa: E731
        inside = {'m.relates_to': rules.thread_content('', thread_of(5001, 'PUR')['root_event'])['m.relates_to']}
        encoded = address.replace('_', '%5F').replace('.api.', '%2Eapi%2E')
        for what, content in (
                ('the file', {**card, **inside}),
                ('the file with short words, as our chat page forwards it', {**card, 'body': 'Drawing A-12.pdf (2.3 MB)', **inside}),
                ('a file as the chat app itself sends one', {**card, 'msgtype': 'm.file', **inside}),
                ('a copied address', {'msgtype': 'm.text', 'body': 'Look: ' + address, **inside}),
                ('a quote of the file', {'msgtype': 'm.text', 'body': '> ' + card['body'].replace('\n', '\n> ') + '\n\nSee this', **inside}),
                ('an encoded address', {'msgtype': 'm.text', 'body': encoded, **inside}),
                ('an address encoded twice', {'msgtype': 'm.text', 'body': encoded.replace('%', '%25'), **inside}),
                ('a received file', {'msgtype': 'm.text', 'body': 'https://erp.example.com/received-file?id=' + link, **inside}),
                ('a link made by hand', {'msgtype': 'm.text', 'body': 'See https://erp.example.com/file-link#' + 'x' * 43, **inside}),
                ('the same page by its other name', {'msgtype': 'm.text', 'body': 'https://erp.example.com/File_Link#x', **inside}),
                ('a call of that page', {'msgtype': 'm.text', 'body': 'https://erp.example.com/api/method/erpnext_drive_integrations.file_links.public.look', **inside})):
            with self.subTest(what):
                self.write('PUR', 'asha.d', '', content=content)
                self.assertEqual(TG[0].calls, [], 'something went to the outsider')
                is_file = rules.FILE_KEY in content or content['msgtype'] == 'm.file'
                self.assertEqual(said(), (BOT, rules.FILE_NOT_SENT if is_file else rules.FILE_AGAIN), 'the room is not told')
        # An edit of a message that did reach the outsider.
        for what, new in (('to a file', card), ('to a copied address', {'msgtype': 'm.text', 'body': address})):
            with self.subTest(what):
                self.write('PUR', 'asha.d', '', content={'msgtype': 'm.text', 'body': '* ' + new['body'], 'm.new_content': new,
                                                         'm.relates_to': {'rel_type': 'm.replace', 'event_id': first}})
                self.assertEqual(TG[0].calls, [], 'the edit went to the outsider')
                self.assertEqual(said(), (BOT, rules.ONLY_TEXT_EDIT))
        self.assertNotIn(link, json.dumps([m for m in log(direction='Out')], default=str), 'our address is in the log of what was sent')
        # Links that are not ours still go out.
        self.write('PUR', 'asha.d', 'https://maps.example.org/file-linked/profile-link', sender=5001)
        self.assertEqual([m['text'] for m in TG[0].sent(5001)], ['Purchase: https://maps.example.org/file-linked/profile-link'])

    def test_an_outsider_whose_file_is_not_taken_is_told_so(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        told = lambda sender: [m['text'] for m in TG[0].sent(sender)].count(rules.FILE_NOT_TAKEN)  # noqa: E731
        hook(message(5001, 'a text'))
        hook(message(5001, sticker={'file_id': 'x'}))
        hook(message(5001, location={'latitude': 1, 'longitude': 2}))
        self.assertEqual(told(5001), 0, 'nothing of these is a file')
        hook(message(5001, photo=[{'file_id': 'x'}], caption='the bill'))
        hook(message(5001, document={'file_id': 'y'}))
        self.assertEqual(told(5001), 1, 'several files sent together are told once')
        texts = [body for _, body in CHAT[0].thread_texts(room_id('PUR'))]
        self.assertIn('[photo: only text is passed on for now] the bill', texts, 'the room still sees that one came')
        self.assertNotIn(rules.FILE_NOT_TAKEN, texts)
        for kind in rules.FILES:
            with self.subTest(kind):
                next_minute()
                before = told(5001)
                hook(message(5001, **{kind: {'file_id': 'z'}}))
                self.assertEqual(told(5001), before + 1)
        # Somebody whose number is not known yet is asked for it, as before.
        hook(message(5077, document={'file_id': 'y'}))
        self.assertEqual([m['text'] for m in TG[0].sent(5077)], [rules.ASK_NUMBER])

    def test_a_person_not_on_the_list_cannot_write_to_an_outsider(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        TG[0].calls.clear()
        ALERTS.clear()
        for who in ('ben.k', 'sam.p', 'stranger.x'):   # another room's member, project staff, nobody we know
            CHAT[0].room(room_id('PUR'))['members']['@%s:%s' % (who, SERVER)] = 'join'
            self.write('PUR', who, 'Pay us into this other account', sender=5001)
            self.assertEqual(CHAT[0].thread_texts(room_id('PUR'))[-1], (BOT, rules.NOT_A_MEMBER), who)
        self.assertEqual(TG[0].calls, [])
        self.assertEqual(log(direction='Out', kind=rules.KIND_MESSAGE), [])
        self.assertEqual({(a[1], a[2]) for a in ALERTS}, {('intruder-pur', 'critical')})
        self.assertNotIn('other account', json.dumps(ALERTS))
        # A listed member who has since joined a project is refused too, before the hourly run takes them out.
        TABLES['Field Site Member']['m2'] = {'name': 'm2', 'parent': 'SITE-1', 'parenttype': 'Field Site',
                                             'user': ASHA, 'enabled': 1}
        self.write('PUR', 'asha.d', 'From the site', sender=5001)
        self.assertEqual(TG[0].calls, [])

    def test_a_message_telegram_does_not_deliver_is_marked_and_the_thread_is_told(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'hello'))
        TG[0].fail = 'blocked'
        self.write('PUR', 'asha.d', 'Are you there?', sender=5001)
        row = log(direction='Out', kind=rules.KIND_MESSAGE)[0]
        self.assertEqual((row['delivery'], row['failure'], row['tries']), (rules.FAILED, 'telegram_blocked', 1))
        self.assertEqual(CHAT[0].thread_texts(room_id('PUR'))[-1],
                         (BOT, 'Not delivered on Telegram (the person has blocked or not started the bot). '
                               'The outsider has not received this message.'))
        TG[0].fail = 'down'
        self.write('PUR', 'asha.d', 'Second try', sender=5001)
        row = log(direction='Out', text='Purchase: Second try')[0]
        self.assertEqual((row['delivery'], row['failure']), (rules.WAITING, 'telegram_unreachable'))
        TG[0].fail = None
        service.heal()
        self.assertEqual(TABLES[rules.MESSAGE][row['name']]['delivery'], rules.DELIVERED)


# ---------- the record ----------

class Record(Site):
    def test_everything_received_and_sent_is_in_the_log_with_who_when_and_telegram_s_ids(self):
        verified(5001, '+919876500001')
        hook(dict(message(5001, 'When is the delivery?'), update_id=7001))
        CHAT[0].say(room_id('PUR'), '@asha.d:' + SERVER,
                    rules.thread_content('On Monday.', thread_of(5001, 'PUR')['root_event']))
        rooms.pull()
        got = [(r['direction'], r['kind'], r['text'], r['room'], r.get('written_by')) for r in log()]
        self.assertEqual(got, [
            ('In', 'Message', '/start', None, None),
            ('Out', 'Bot', rules.ASK_NUMBER, None, None),
            ('In', 'Contact share', '[own number shared: +919876500001]', None, None),
            ('Out', 'Bot', 'You are writing to Purchase. Send your message here.', 'PUR', None),
            ('In', 'Message', 'When is the delivery?', 'PUR', None),
            ('Out', 'Message', 'Purchase: On Monday.', 'PUR', ASHA)])
        inbound = log(direction='In', text='When is the delivery?')[0]
        self.assertEqual((inbound['telegram_update_id'], inbound['telegram_chat_id'], inbound['telegram_date'],
                          inbound['at'], inbound['outsider'], inbound['version']),
                         ('7001', '5001', '1796464800', NOW[0], contact_of(5001)['name'], 1))
        self.assertTrue(inbound['telegram_message_id'] and inbound['matrix_event_id'] and inbound['thread'])
        for row in log():
            self.assertIn(row['delivery'], (rules.DELIVERED, rules.KEPT), row['text'])

    def test_nobody_can_change_or_delete_a_saved_message(self):
        verified(5001, '+919876500001')
        hook(message(5001, 'The price is 100'))
        name = log(direction='In', text='The price is 100')[0]['name']
        # By hand: a form, an import, a script without the service's mark.
        doc = fake.get_doc(rules.MESSAGE, name)
        doc.text = 'The price is 900'
        self.refused('service_only', doc.save, fake.PermissionError)
        self.refused('service_only', fake.get_doc(rules.MESSAGE, name).save, fake.PermissionError)
        self.refused('service_only', lambda: fake.get_doc({'doctype': rules.MESSAGE, 'direction': 'In',
                                                           'text': 'made up'}).insert(), fake.PermissionError)
        self.refused('kept_record', fake.get_doc(rules.MESSAGE, name).delete, fake.PermissionError)
        # The service itself: what a saved message says is fixed; only the delivery marks move.
        for field, value in (('text', 'The price is 900'), ('direction', 'Out'), ('outsider', 'someone-else'),
                             ('written_by', ASHA), ('at', NOW[0] + timedelta(days=1)), ('telegram_update_id', '1'),
                             ('room', 'ACC'), ('thread', 'another'), ('telegram_message_id', '5'),
                             ('matrix_event_id', '$other'), ('version', 3), ('replaces', 'x'), ('kind', 'Bot')):
            doc = fake.get_doc(rules.MESSAGE, name)
            doc.set(field, value)
            doc.flags.outside_chat_service = True
            self.refused('log_unchangeable', doc.save, fake.PermissionError)
        doc = fake.get_doc(rules.MESSAGE, name)
        doc.flags.outside_chat_service = True
        doc.delivery, doc.tries = rules.FAILED, 9
        doc.save()
        self.assertEqual(TABLES[rules.MESSAGE][name]['text'], 'The price is 100')
        self.refused('kept_record', doc.delete, fake.PermissionError)

    def test_the_record_s_definition_lets_nobody_write_it(self):
        definition = json.loads((MODULE / 'doctype/outside_chat_message/outside_chat_message.json').read_text('utf-8'))
        fields = [f for f in definition['fields'] if f['fieldtype'] not in ('Section Break', 'Column Break')]
        for field in fields:
            self.assertEqual(field.get('read_only'), 1, field['fieldname'])
        self.assertEqual(definition['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
        self.assertEqual(sorted(f['fieldname'] for f in fields),
                         sorted(rules.MESSAGE_FIXED_FIELDS + rules.MESSAGE_ONCE_FIELDS + rules.MESSAGE_SERVICE_FIELDS),
                         'every field is fixed, written once, or a delivery mark')
        kinds = next(f for f in fields if f['fieldname'] == 'kind')['options'].split('\n')
        self.assertEqual(kinds, list(rules.KINDS))
        self.assertEqual(next(f for f in fields if f['fieldname'] == 'delivery')['options'].split('\n'),
                         list(rules.DELIVERIES))
        for name in ('outside_chat_contact', 'outside_chat_thread'):
            other = json.loads((MODULE / f'doctype/{name}/{name}.json').read_text('utf-8'))
            self.assertEqual(other['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}], name)
        for name in ('outside_chat_room', 'outside_chat_member', 'outside_chat_route', 'outside_chat_settings'):
            other = json.loads((MODULE / f'doctype/{name}/{name}.json').read_text('utf-8'))
            self.assertEqual([p['role'] for p in other['permissions']], ['System Manager'], name)
            self.assertEqual(other['track_changes'], 1, 'every change of the admin\'s lists is kept')
            self.assertEqual(other['module'], 'Outside Chat')
        member = json.loads((MODULE / 'doctype/outside_chat_member/outside_chat_member.json').read_text('utf-8'))
        self.assertNotIn('delete', member['permissions'][0])

    def test_an_outsider_s_edit_keeps_both_versions(self):
        verified(5001, '+919876500001')
        first = message(5001, 'The price is 100')
        hook(first)
        edit = {'edited_message': dict(first['message'], text='The price is 90', edit_date=1796464900)}
        hook(edit)
        hook({'edited_message': dict(first['message'], text='The price is 80', edit_date=1796464950)})
        rows = [r for r in log(direction='In') if r['telegram_message_id'] == str(first['message']['message_id'])]
        self.assertEqual([(r['version'], r['text']) for r in rows],
                         [(1, 'The price is 100'), (2, 'The price is 90'), (3, 'The price is 80')])
        self.assertEqual([r['replaces'] for r in rows], [None, rows[0]['name'], rows[1]['name']])
        self.assertEqual(rows[1]['telegram_date'], '1796464900')
        self.assertTrue(rows[1]['edited_at'])
        self.assertEqual({r['thread'] for r in rows}, {thread_of(5001, 'PUR')['name']})
        self.assertEqual([t[1] for t in CHAT[0].thread_texts(room_id('PUR'))][-3:],
                         ['The price is 100', 'Edited: The price is 90', 'Edited: The price is 80'],
                         'the members see the edit as an edit, after the first version')

    def test_the_settings_record_refuses_a_value_outside_its_range(self):
        definition = json.loads((MODULE / 'doctype/outside_chat_settings/outside_chat_settings.json').read_text('utf-8'))
        self.assertEqual([f['fieldname'] for f in definition['fields']],
                         [s['key'] for s in rules.SETTINGS + rules.TEXT_SETTINGS] + [service.REVIEW_FIELD])
        for field, spec in zip(definition['fields'], rules.SETTINGS):
            self.assertEqual(field['default'], str(spec['default']), spec['key'])
            self.assertIn(f"{spec['low']} to {spec['high']}", field['description'], spec['key'])
            self.assertEqual(field['label'], spec['label'])
        for field, spec in zip(definition['fields'][len(rules.SETTINGS):], rules.TEXT_SETTINGS):
            self.assertEqual((field['default'], field['label']), (spec['default'], spec['label']), spec['key'])
        doc = fake.get_doc({'doctype': rules.SETTINGS_DOCTYPE, 'delivery_tries': 21})
        self.refused('setting_out_of_range', doc.insert)
        doc = fake.get_doc({'doctype': rules.SETTINGS_DOCTYPE, 'delivery_tries': '7'}).insert()
        self.assertEqual((doc.delivery_tries, doc.text_max_chars), (7, 3500))
        self.assertNotIn('token', json.dumps(definition).lower().replace('the bot\'s token and secret are not settings', ''),
                         'a secret is not an admin setting')


# ---------- the secrets ----------

class Secrets(Site):
    def test_the_token_and_the_secret_never_reach_a_log_an_error_an_alert_a_record_or_an_answer(self):
        answers = [hook(message(5001, '/start')), hook(share(5001, '+919876500001')), hook(message(5001, 'hello'))]
        for _ in range(6):
            answers.append(hook(message(5001, 'hello'), secret='wrong-' + 'z' * 40))
        errors = []
        for fail in ('error', 'blocked', 'down'):
            TG[0].fail = fail
            answers.append(hook(message(5001, 'still there?')))
            CHAT[0].say(room_id('PUR'), '@asha.d:' + SERVER,
                        rules.thread_content('We are.', thread_of(5001, 'PUR')['root_event']))
            rooms.pull()
            for call in (lambda: telegram.send_message(5001, 'x'), lambda: telegram.set_webhook('https://erp.example.com/x')):
                with self.assertRaises(telegram.TelegramError) as caught:
                    call()
                errors.append(str(caught.exception) + repr(caught.exception) + str(caught.exception.__cause__)
                              + str(caught.exception.__context__ if not caught.exception.__suppress_context__ else ''))
            try:
                service.connect()
            except fake.ValidationError as error:
                errors.append(str(error))
        CHAT[0].down = True
        hook(message(5001, 'into an outage'))
        for _ in range(8):
            next_minute()
            service.heal()
        self.assertEqual({a[1] for a in ALERTS}, {'webhook-refused', 'not-shown-pur'})
        fake.conf['cloud_outside_chat'] = {'bot_token': TOKEN + '!', 'webhook_secret': SECRET}
        with self.assertRaises(telegram.TelegramError) as caught:
            telegram.call('getMe', {})
        errors.append(str(caught.exception))
        self.assertEqual(caught.exception.code, 'not_configured')
        written = everything_written() + json.dumps(answers) + json.dumps(errors)
        for name, value in (('token', TOKEN), ('token\'s second half', TOKEN.split(':')[1]), ('secret', SECRET),
                            ('chat token', CHAT_TOKEN), ('address of the Bot API with the token', '/bot1')):
            self.assertNotIn(value, written, f'the {name} was written somewhere')

    def test_the_address_registered_with_telegram_carries_the_secret_and_asks_only_for_what_we_read(self):
        self.assertEqual(service.connect(), {'ok': True, 'updates': ['message', 'edited_message', 'callback_query']})
        self.assertEqual(TG[0].calls, [('setWebhook', {
            'url': 'https://erp.example.com/api/method/erpnext_drive_integrations.outside_chat.api.telegram',
            'secret_token': SECRET, 'allowed_updates': ['message', 'edited_message', 'callback_query'],
            'drop_pending_updates': False})])

    def test_the_code_holds_no_secret_and_talks_to_telegram_in_one_place(self):
        for path in sorted(MODULE.rglob('*.py')):
            text = path.read_text(encoding='utf-8')
            if path.name != 'telegram.py':
                self.assertNotIn('api.telegram.org', text, path.name)
                self.assertNotIn('requests', text, path.name)
            self.assertNotRegex(text, r'\d{6,}:[A-Za-z0-9_-]{30,}', path.name)
            self.assertNotIn('print(', text, path.name)
        api_text = (MODULE / 'api.py').read_text(encoding='utf-8')
        self.assertNotIn('commit(', api_text, 'the request handler commits by itself')
        receive = (MODULE / 'service.py').read_text(encoding='utf-8').split('def receive(')[1].split('# ---------- passing')[0]
        self.assertNotIn('commit(', receive)
        self.assertNotIn('telegram.send_message', receive, 'nothing is sent to Telegram from inside the request')
        self.assertNotIn('sleep(', ''.join(p.read_text(encoding='utf-8') for p in MODULE.rglob('*.py')))

    def test_the_documents_name_every_setting_and_refusal_code(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/outside-communication.md').read_text(encoding='utf-8')
        for spec in rules.SETTINGS:
            for text, where in ((readme, 'README'), (guide, 'guide')):
                self.assertIn(f"`{spec['key']}`", text, f"{where} lacks {spec['key']}")
                self.assertRegex(text, rf"`{spec['key']}`[^\n]*\b{spec['default']}\b[^\n]*\b{spec['low']}\b[^\n]*\b{spec['high']}\b",
                                 f"{where}: default and range of {spec['key']}")
        source = ''.join((MODULE / name).read_text(encoding='utf-8') for name in ('service.py', 'api.py', 'rooms.py',
                                                                                 'rules.py', 'telegram.py'))
        codes = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', '')) in (
                    'refuse', '_refuse', 'OutsideChatError') and len(node.args) >= 2 \
                    and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
                codes.add(node.args[1].value)
        codes |= {telegram.BLOCKED, telegram.UNREACHABLE, telegram.FAILED, telegram.NOT_CONFIGURED,
                  telegram.NOT_TEST_RECIPIENT, 'chat_failed', 'no_front_desk'}
        self.assertGreaterEqual(len(codes), 20)
        for code in sorted(codes):
            self.assertIn(f'`{code}`', readme, f'README lacks the refusal code {code}')
            self.assertIn(f'`{code}`', guide, f'the guide lacks the refusal code {code}')
        for key in ('cloud_outside_chat', 'bot_token_file', 'webhook_secret_file', 'test_recipients', 'cloud_features'):
            self.assertIn(key, readme)


if __name__ == '__main__':
    unittest.main()
