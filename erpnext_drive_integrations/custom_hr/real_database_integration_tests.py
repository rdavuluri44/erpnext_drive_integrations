"""Two people at the same moment, and a blocked person's old sign-in, on a real database (P312, 22 December 2026).

Run on a marked test site only, naming it:

    bench --site <site> execute erpnext_drive_integrations.custom_hr.real_database_integration_tests.run \
        --kwargs '{"site": "<site>"}'

Unlike the other live checks (`integration_tests` and its two neighbours, which roll everything back on one
connection) these need committed rows: a second connection sees nothing else. Every row is made up, every document
the run inserts is written down in a file of the site first, with the moment it was made, and all of them are deleted at
the end, also after a failure. A run that was killed is cleaned up by the next one, or by `clean`. One run at a time.
Nobody else hears of it: no notice, mail, push or background job leaves the run (`nobody_told`).

Each request (`own_row` makes none) goes through Frappe's own web application (`frappe.app.application`) in its own thread, so it has its own
database connection, its own transaction, the real sign-in checks, and Frappe's real commit, rollback and error answer.
The sign-in is made as the sign-in service's verified answer makes it, then the app's OAuth sign-in runs for real.
Only the sign-in service itself is played (`SignInService`), as the test site has no key phone.

* `approvals`: two approvers on one entry (both approve; one approves and one rejects), two lists that overlap in the
  opposite order, one signature sent twice, one request ID sent twice.
* `marks`: a supervisor's mark sent twice at the same moment, and two marks of one worker at the same moment.
* `block`: a person with a live session, app token, send-only token and phone key is blocked; every call is refused.
* `block_lock_error`: the database breaks the block's transaction half way, also at the resend; the answer must say
  what is true.
* `own_row`: calls `request_log.once` itself, each time on a connection of its own, not through the web application:
  what the request log's look for its own row finds after such an error, read by read, twice in a row; and
  that a check-in's cue and a face phone's challenge are there again for the resend.

Over all of them `undone` counts the calls the request log answered as undone: just those a lock error undid.
"""
import base64
import contextvars
import hashlib
import json
import os
import secrets
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import frappe
from frappe.utils import add_days, get_datetime, now_datetime, nowdate

from erpnext_drive_integrations.custom_hr import admin_tools, app_settings, face_crypto, face_phone, presence
from erpnext_drive_integrations.custom_hr import presence_rules, request_log
from erpnext_drive_integrations.custom_hr import send_token, service, signin_service, teams
from erpnext_drive_integrations.portal import mobile, native_app, sso

JOURNAL = 'real-database-check.journal'  # in the site's own folder, which is not served; Frappe empties its cache at will
DOMAIN = 'example.net'
API = 'erpnext_drive_integrations.custom_hr.api.'
ENTRY = 'Field Attendance Entry'
REASON = 'Made-up check on the test site'
LOCK_ERRORS = {1213: 'deadlock', 1020: 'record changed', 1205: 'wait timeout'}


def require_test_site(site):
    """A marked test copy (deployment tier and site config, as P38), and the one the operator named."""
    app_settings.require_test_tier()
    if site != frappe.local.site:
        frappe.throw('Name the test site: this check commits made-up rows and deletes them again.')


# ---------- every row made is written down, and deleted at the end ----------

@contextmanager
def only_run():
    """The journal, held by this process: a second run, or `clean` beside a run, would delete rows still in use."""
    import fcntl
    app_settings.require_test_tier()
    with open(frappe.get_site_path(JOURNAL), 'a+', encoding='utf-8') as file:  # emptied, never removed: the lock is on it
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another run of this check holds the journal. Nothing was done.')  # Bench hides an Exception
        yield file


@contextmanager
def journal(file):
    """Every document inserted by this process, in any thread, is written down before its transaction can commit."""
    from frappe.model.base_document import BaseDocument
    real, one_at_a_time = BaseDocument.db_insert, threading.Lock()

    def db_insert(self, *args, **kwargs):
        answer = real(self, *args, **kwargs)
        with one_at_a_time:
            file.write(json.dumps([self.doctype, str(self.name), str(self.creation)]) + '\n')
            file.flush()
            os.fsync(file.fileno())  # also there after a power cut
        return answer
    with patch.object(BaseDocument, 'db_insert', db_insert):
        yield


@contextmanager
def nobody_told():
    """Nothing of the run reaches a person. The HR Heads are told of a worker's first team and of a site's project
    managers, and the admins of a blocked person: those rows are not written, except for the run's own people. Theirs
    are marked as dealt with, so the minute's sweep mails nobody. No background job and no mail is queued either."""
    from frappe.email.doctype.email_queue.email_queue import QueueBuilder
    from frappe.model.document import Document
    from frappe.utils.background_jobs import Queue
    from erpnext_drive_integrations.notifications import rules
    kept_back, real = Counter(), Document.insert

    def insert(self, *args, **kwargs):
        if self.doctype in ('Notification Log', 'Notification Record', 'System Alert'):
            if not ours(self.get('for_user') or self.get('user')):
                kept_back[self.doctype] += 1
                return self
            if self.doctype == 'Notification Record' and not self.channel:
                self.channel, self.sent_at = rules.NO_MAIL, now_datetime()
        return real(self, *args, **kwargs)

    def none(what):
        def instead(*args, **kwargs):
            kept_back[what] += 1
        return instead
    with patch.object(Document, 'insert', insert), patch.object(Queue, 'enqueue_call', none('background job')), \
            patch.object(QueueBuilder, 'process', none('mail')):
        yield kept_back


def ours(user):
    return str(user or '').startswith('rdb') and str(user).endswith('@' + DOMAIN)


def clean():
    """Delete what a run left: the documents in the journal, and every sign-in row of its made-up people."""
    with only_run() as file:
        return _clean(file)


def _clean(file):
    frappe.db.rollback()
    file.seek(0)
    text = file.read()
    text = text[:text.rfind('\n') + 1]  # a row cut off by a kill was never committed
    file.truncate(len(text))
    if not text:
        return []
    rows = [json.loads(row) for row in text.splitlines()]
    people = sorted({name for doctype, name, _made in rows if doctype == 'User'})
    if not all(map(ours, people)):
        frappe.throw('The journal names an account this check did not make. Nothing was deleted.')
    by_type = {}
    for doctype, name, made in rows:
        by_type.setdefault(doctype, set()).add((name, get_datetime(made)))
    from frappe.utils.global_search import sync_global_search
    sync_global_search()  # Frappe writes its search index later, by a job: now, so that it is deleted with the rest
    for left in reversed(range(10)):
        try:
            others = _delete(by_type, people)
            break
        except (frappe.QueryDeadlockError, frappe.QueryTimeoutError):  # a background job wrote at that moment
            frappe.db.rollback()
            if not left:
                raise
            time.sleep(1)
    if people:
        with sso.registry() as db:
            marks = ','.join('?' * len(people))
            for table in ('browsers', 'sessions', 'mobile_codes', 'mobile_tokens', 'phone_beats'):
                db.execute(f'DELETE FROM {table} WHERE user IN ({marks})', people)
    for user in people:
        signin_service.forget_key(user)
        frappe.clear_cache(user=user)
    # What the journal does not hold: rows a background worker wrote for these people and the error log, which Frappe
    # keeps in its cache first. Only what those very accounts own: a tester may have made an account that looks like them.
    from frappe.deferred_insert import save_to_db
    save_to_db()
    left = []
    for wait in (5, 0) if people else ():
        left = [table for table in frappe.db.get_tables() if table.startswith('tab')
                and frappe.db.has_column(table[3:], 'owner')
                and frappe.db.sql(f'SELECT 1 FROM `{table}` WHERE owner IN %s LIMIT 1', (tuple(people),))]
        if wait:
            for table in left:
                frappe.db.sql(f'DELETE FROM `{table}` WHERE owner IN %s', (tuple(people),))
            frappe.db.commit()
            time.sleep(wait)
    if not left:
        file.truncate(0)
    print('REAL_DATABASE_TEST_DATA_REMOVED', len(rows), 'rows,', 'left:', left or 'nothing', '(the journal is kept),' if left
          else '-', 'not touched under a name used again:', others or 'none')
    return left


def _delete(by_type, people):
    """Only a row with the name and the moment of the journal: a rollback gives a numbered name back to its series, and
    the next record, a tester's, gets it. Answers those records."""
    others = []
    for doctype, rows in by_type.items():
        names = {name for name, _made in rows}
        for name, made in frappe.db.sql(f'SELECT name, creation FROM `tab{doctype}` WHERE name IN %s',
                                        (tuple(sorted(names)),)):
            if (str(name), made) not in rows:
                others.append(f'{doctype} {name}')
                names.discard(str(name))
                continue
            frappe.db.delete(doctype, {'name': name, 'creation': made})
        if names:  # also of a record the database undid: the index keeps that one's words all the same
            frappe.db.sql('DELETE FROM `__global_search` WHERE doctype=%s AND name IN %s', (doctype, tuple(names)))
    if people:
        frappe.db.sql('DELETE FROM `tabSessions` WHERE user IN %s', (tuple(people),))
        frappe.db.sql('DELETE FROM `__Auth` WHERE doctype=%s AND name IN %s', ('User', tuple(people)))
    frappe.db.commit()
    return others


# ---------- the sign-in service, played ----------

class SignInService:
    """What `signin_service` and `signup` ask the sign-in service, with its own answers' shape: the person with their
    keys, and a command that records a suspension on the person and leaves the key there, as the real one does."""

    def __init__(self):
        self.people, self.during_suspend = {}, None

    def enrol(self, user, public_spki):
        pk = len(self.people) + 1
        self.people[user] = {'pk': pk, 'username': user, 'attributes': {'app_keys': {
            str(pk): {'kind': 'phone', 'public_key_spki': public_spki}}}}

    def user(self, username):
        return self.people.get(username)

    def pages(self, path):
        return []

    def call(self, method, path, data=None, ok=()):
        parts = urlsplit(path)
        if parts.path.startswith('core/users/'):
            return next(p for p in self.people.values() if str(p['pk']) == parts.path.split('/')[2])
        query = parse_qs(parts.query)
        person = next(p for p in self.people.values() if str(p['pk']) == query['person'][0])
        if query['action'][0] == 'suspend':
            if self.during_suspend:
                self.during_suspend()
            person['attributes']['app_keys_suspension'] = {'since': 'now', 'reason': query['reason'][0]}
        return {'passing': True}


# ---------- requests, each on its own connection ----------

class Answer:
    def __init__(self, response):
        self.status, self.location = response.status_code, response.headers.get('Location')
        self.body = response.get_json(silent=True) or {}
        self.message = self.body.get('message')
        self.code = self.body.get('code') or (self.message.get('code') if isinstance(self.message, dict) else None)

    def __repr__(self):
        return f'{self.status} {self.code or self.body.get("exc_type") or "ok"}'

    @property
    def changed(self):
        """The app says that the record changed since it was opened (HttpTransport.answer)."""
        return self.status == 417 and (self.code or self.body.get('exc_type')) in ('changed', 'TimestampMismatchError')

    @property
    def sent_again(self):
        """The app keeps the decision and sends the same request again by itself (core/SignedDecision.keeps, and
        `signature_used` until `request_status` says it was done: app/Account.decided)."""
        return self.status in range(500, 600) or self.status == 429 or self.code in ('in_progress', 'signature_used')


class Call(threading.Thread):
    """`fn` in a thread with nothing of this one's Frappe state; `result()` gives its answer or raises its error.
    `end_all` waits for every one that nobody asked, after `Other.end_all` let them go on."""
    begun = []

    def __init__(self, fn):
        super().__init__(daemon=True)
        self.fn, self.value, self.error = fn, None, None
        self.begun.append(self)
        self.start()

    def run(self):
        try:
            self.value = contextvars.Context().run(self.fn)
        except BaseException as error:  # noqa: BLE001 - raised again in result()
            self.error = error

    def result(self):
        self.join(120)
        assert not self.is_alive(), 'a request did not end within two minutes'
        if self.error:
            raise self.error
        return self.value

    @classmethod
    def end_all(cls):
        while cls.begun:
            call = cls.begun.pop()
            call.join(120)
            assert not call.is_alive(), 'a request did not end within two minutes'


class Web:
    def __init__(self):
        self.site, self.host = frappe.local.site, frappe.conf.host_name

    def begin(self, path, http='POST', body=None, form=None, headers=None):
        """Send one request on its own connection; answers at `.result()`."""
        def go():
            from frappe.utils import get_test_client
            data = json.dumps(body).encode() if body is not None else urlencode(form).encode() if form else b''
            kind = 'application/json' if body is not None else 'application/x-www-form-urlencoded'
            return Answer(get_test_client(use_cookies=False).open(
                path, method=http, data=data, content_type=kind if data else None, base_url=self.host, buffered=True,
                headers={'X-Frappe-Site-Name': self.site, 'Accept': 'application/json', **(headers or {})}))
        return Call(go)

    def send(self, *args, **kwargs):
        return self.begin(*args, **kwargs).result()


class Person:
    """A made-up person with a phone key, signed in on the key phone's app."""

    def __init__(self, web, service_, user):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        self.web, self.user, self.key, self.made = web, user, ec.generate_private_key(ec.SECP256R1()), {}
        self.spki = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        service_.enrol(user, self.spki)

    def sign_in(self):
        site, host, user = self.web.site, self.web.host, self.user

        def browser():
            """What `sso.callback` does once the sign-in service's ID token is verified."""
            from frappe.app import CallbackManager
            from frappe.auth import HTTPRequest
            from werkzeug.test import EnvironBuilder
            from werkzeug.wrappers import Request
            frappe.init(site, force=True, is_request=True)
            try:
                frappe.local.request = Request(EnvironBuilder('/', base_url=host).get_environ())
                frappe.local.request.after_response = CallbackManager()
                frappe.connect(set_admin_as_user=False)
                frappe.local.form_dict = frappe._dict()
                frappe.local.http_request = HTTPRequest()
                now = int(time.time())
                frappe.flags.cloud_oidc_claims = {'sid': secrets.token_hex(16), 'sub': 'check-' + user,
                                                  'auth_time': now, 'unformat_device': 'phone', 'amr': ['user']}
                frappe.local.login_manager.login_as(user)
                frappe.db.commit()
                raw = next(value for name, value, *_ in frappe.flags.cloud_cookies if name == sso.BROWSER_COOKIE)
                return frappe.session.sid, raw, frappe.session.data.csrf_token
            finally:
                frappe.destroy()
        sid, raw, csrf = Call(browser).result()
        self.cookies = {'Cookie': f'sid={sid}; {sso.BROWSER_COOKIE}={raw}'}
        self.csrf = {'X-Frappe-CSRF-Token': csrf or ''}
        client, verifier = native_app.client_id(), secrets.token_urlsafe(48)
        link = frappe.db.get_value('OAuth Client', client, 'default_redirect_uri')
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        code = self.web.send('/api/method/frappe.integrations.oauth2.authorize?' + urlencode({
            'client_id': client, 'redirect_uri': link, 'response_type': 'code', 'scope': 'all openid', 'state': 'x' * 24,
            'code_challenge': challenge, 'code_challenge_method': 'S256'}), 'GET', headers=self.cookies)
        code = parse_qs(urlsplit(code.location or '').query).get('code')
        assert code, 'the app sign-in gave no code'
        pair = self.web.send('/api/method/frappe.integrations.oauth2.get_token', form={
            'grant_type': 'authorization_code', 'code': code[0], 'redirect_uri': link, 'client_id': client,
            'code_verifier': verifier}).body
        assert pair.get('access_token'), 'the app sign-in gave no token'
        self.refresh, self.client = pair['refresh_token'], client
        self.token = {'Authorization': 'Bearer ' + pair['access_token']}
        return self

    def signature(self, method, body):
        document = json.dumps({
            'user': self.user, 'method': method, 'request_id': body['request_id'], 'clock_offset_s': 0,
            'body_sha256': presence_rules.body_digest(json.dumps(body).encode()),
            'signed_at': now_datetime().isoformat()}).encode()
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        proof = self.key.sign(presence_rules.message(presence_rules.DECISION, document), ec.ECDSA(hashes.SHA256()))
        return {presence_rules.DECISION_HEADER: '.'.join(
            base64.urlsafe_b64encode(part).rstrip(b'=').decode() for part in (document, proof))}

    def decide(self, method, body, signature=None, sign_in=None):
        """Begin one signed decision, as the app sends it: sent again, it carries the signature it was made with."""
        body.setdefault('request_id', 'rdb-' + secrets.token_hex(12))
        if signature is None:
            signature = self.made.get(body['request_id']) or self.signature(method, body)
        self.made.setdefault(body['request_id'], signature)
        return self.web.begin('/api/method/' + method, body=body, headers={
            **(sign_in or self.token), **signature})


# ---------- a connection of nobody's request ----------

class Other:
    """A plain connection of its own to the site's database. `end_all` lets go of the locks of any left open."""
    open = []

    def __init__(self):
        from frappe.database import get_db
        conf = frappe.conf
        db = get_db(socket=conf.db_socket, host=conf.db_host, port=conf.db_port, user=conf.db_user or conf.db_name,
                    password=conf.db_password, cur_db_name=conf.db_name)
        db.connect()
        self.keep, self.connection = db, db._conn
        self.open.append(self)

    def sql(self, query, values=()):
        cursor = self.connection.cursor()
        cursor.execute(query, values)
        return cursor.fetchall()

    def end(self):
        self.open.remove(self)
        self.connection.close()  # the database rolls back what was not committed

    @classmethod
    def end_all(cls):
        for other in list(cls.open):
            other.end()

    def lock(self, doctype, name):
        self.sql(f'SELECT name FROM `tab{doctype}` WHERE name=%s FOR UPDATE', (name,))

    def lock_all(self, doctype):
        """Every row and gap, so nobody inserts. Tried again when a background job wrote a row at that moment."""
        for left in reversed(range(10)):
            try:
                return self.sql(f'SELECT name FROM `tab{doctype}` FOR UPDATE')
            except Exception as error:  # noqa: BLE001 - either database driver's
                self.connection.rollback()
                if not left or error.args[0] not in LOCK_ERRORS:
                    raise

    def weigh(self):
        """The database ends the lighter transaction of a deadlock: this one is made the heavier. One that wrote to a
        table without transactions, as Frappe's search index is, counts as heavier than any other."""
        self.sql('CREATE TEMPORARY TABLE rdb_weight (n INT) ENGINE=MyISAM')
        self.sql('INSERT INTO rdb_weight VALUES (1)')
        for number in range(400):
            self.sql('INSERT INTO `tabVersion` (name, creation, modified) VALUES (%s, NOW(), NOW())',
                     (f'rdb-weight-{number}',))


@contextmanager
def own_connections():
    """The database's number of every connection this process opens from now on, in any thread."""
    from frappe.database.database import Database
    real = Database.connect

    def connect(self):
        real(self)
        OWN.add(self._conn.thread_id())
    OWN.clear()
    with patch.object(Database, 'connect', connect):
        yield


OWN = set()


def wait_for_waiters(count):
    """Until `count` connections of this run stand at a database lock: the same statement for 0.3 seconds. Those of
    other people and of the site's own jobs, which may be slow or wait as well, do not count."""
    watch, seen = Other(), {}
    try:
        for _ in range(200):
            running = {row[0]: row[7] for row in watch.sql('SHOW FULL PROCESSLIST')
                       if row[0] in OWN and row[4] == 'Query' and row[7] and 'PROCESSLIST' not in str(row[7])}
            seen = {key: seen.get(key, 0) + 1 for key in running.items()}
            if sum(times >= 6 for times in seen.values()) >= count:
                return
            time.sleep(0.05)
        raise AssertionError(f'{count} requests were expected to wait at a lock: {seen}')
    finally:
        watch.end()


@contextmanager
def lock_errors():
    """The database's lock errors, by name, as Frappe meets them in any request of this process."""
    from frappe.database.mariadb.database import MariaDBDatabase as Slow
    from frappe.database.mariadb.mysqlclient import MariaDBDatabase as Fast
    found, seen = [], set()

    def noted(real):
        def is_deadlocked(error):
            if error.args and error.args[0] in LOCK_ERRORS and id(error) not in seen:
                seen.add(id(error))
                found.append((LOCK_ERRORS[error.args[0]], error))  # the error is kept, so its id is not used again
            return real(error)
        return staticmethod(is_deadlocked)
    with patch.object(Fast, 'is_deadlocked', noted(Fast.is_deadlocked)), \
            patch.object(Slow, 'is_deadlocked', noted(Slow.is_deadlocked)):
        yield found


@contextmanager
def undone():
    """The calls that `request_log.once` answers `in_progress` after their action, because their row is gone (not those
    that wait for a first call)."""
    found, real = [], request_log.in_progress

    def in_progress():
        caller = sys._getframe(1)
        if caller.f_code.co_name == 'once' and 'result' in caller.f_locals:
            found.append(caller.f_locals['request_id'])
        return real()
    with patch.object(request_log, 'in_progress', in_progress):
        yield found


# ---------- the run ----------

class Run:
    def __init__(self):
        self.token = 'rdb' + secrets.token_hex(5)
        self.checks, self.faults = [], []
        self.web, self.service = Web(), SignInService()

    def check(self, label, condition, saw=''):
        """Every case runs, also after a wrong answer: the run fails at its end with all of them."""
        (self.checks if condition else self.faults).append(label)
        print('ok   ' if condition else 'FAULT', label, f'[{saw}]' if saw != '' else '')

    # ----- made-up people and records, committed -----

    def account(self, label, roles):
        name = f'{self.token}-{label}@{DOMAIN}'
        doc = frappe.get_doc(dict(doctype='User', email=name, first_name='REAL DB CHECK ' + label, enabled=1,
                                  user_type='System User', send_welcome_email=0,
                                  roles=[{'role': role} for role in ('Desk User', *roles)]))
        doc.flags.no_welcome_mail = True
        doc.insert(ignore_permissions=True)
        return name

    def key_phone(self, label, roles):
        """A person on their key phone. Exempt from the daily check-in, which is not what is checked here."""
        user = self.account(label, roles)
        frappe.get_doc(dict(doctype='Promoter Exemption', user=user, exempt=1, reason=REASON)).insert()
        return Person(self.web, self.service, user)

    def make(self):
        company = frappe.get_all('Company', pluck='name', limit=1)[0]
        self.common = dict(company=company, gender=frappe.get_all('Gender', pluck='name', limit=1)[0],
                           department=frappe.get_all('Department', filters={'company': company, 'is_group': 0},
                                                     pluck='name', limit=1)[0])
        self.marker = self.key_phone('supervisor', ['Field Supervisor'])
        self.supervisor = self.marker.user
        self.one = self.key_phone('approver-one', ['Field Attendance Approver'])
        self.two = self.key_phone('approver-two', ['Field Attendance Approver'])
        self.admin = self.key_phone('admin', ['System Manager'])
        shifts = [frappe.get_doc(dict(doctype='Shift Type', name=f'{self.token} {name}', start_time=start, end_time=end,
                                      enable_auto_attendance=0)).insert(ignore_permissions=True).name
                  for name, start, end in (('Day', '08:00:00', '20:00:00'), ('Night', '20:00:00', '08:00:00'))]
        project = frappe.get_doc(dict(doctype='Project', project_name=self.token, company=company, status='Open')
                                 ).insert(ignore_permissions=True).name
        self.shift, self.site = shifts[0], frappe.get_doc(dict(
            doctype='Field Site', site_name=self.token, company=company, project=project, day_shift=shifts[0],
            night_shift=shifts[1], enabled=1, maximum_accuracy_m=200, approval_required=1, members=[
                dict(user=self.supervisor, team_role='Supervisor', enabled=1, department=self.common['department']),
                dict(user=self.one.user, team_role='Approver', enabled=1),
                dict(user=self.two.user, team_role='Approver', enabled=1)])).insert(ignore_permissions=True).name
        frappe.db.commit()
        for person in (self.one, self.two, self.admin, self.marker):
            person.sign_in()
        frappe.db.commit()  # a new snapshot, after the sign-ins

    def worker(self):
        worker = frappe.get_doc(dict(
            doctype='Employee', first_name='REAL DB CHECK ' + secrets.token_hex(3), date_of_birth='1990-01-01',
            date_of_joining=add_days(nowdate(), -10), status='Active', custom_field_attendance_required=1,
            custom_field_initial_site=self.site, custom_field_initial_supervisor=self.supervisor, **self.common)
            ).insert(ignore_permissions=True).name
        waiting = teams.pending_for(worker)
        if waiting:
            teams.apply(frappe.get_doc(teams.REQUEST, waiting.name), 'Administrator')
            frappe.db.set_value(teams.REQUEST, waiting.name, 'state', teams.rules.APPROVED)
        return worker

    def mark(self, worker):
        """Marked absent: a mark of present needs a face, and the decision and its HR attendance are the same."""
        return dict(employee=worker, site=self.site, shift=self.shift, request_id=secrets.token_hex(16),
                    capture_id=secrets.token_hex(16), revision=0, attendance_status='Absent',
                    work_mode='Not applicable', remarks=REASON, latitude=17, longitude=78, accuracy_m=10,
                    gps_captured_at=str(now_datetime()))

    def entries(self, count):
        """`count` made-up workers, each with one entry that waits for a project manager."""
        names = []
        for _ in range(count):
            worker = self.worker()
            frappe.set_user(self.supervisor)
            try:
                entry = service.capture(self.mark(worker))['name']
                service.submit_entry(entry)
            finally:
                frappe.set_user('Administrator')
            names.append(entry)
        frappe.db.commit()
        return names

    def entry(self, name):
        frappe.db.commit()  # a new snapshot
        return frappe.db.get_value(ENTRY, name, ['employee', 'state', 'attendance', 'reviewed_by', 'revision'],
                                   as_dict=True)

    def decided_once(self, label, names):
        for name in names:
            found = self.entry(name)
            days = frappe.get_all('Attendance', filters={'employee': found.employee}, fields=['name', 'docstatus'])
            self.check(f'{label}: one decision and one HR attendance',
                       found.state == 'Approved' and [(d.name, d.docstatus) for d in days] == [(found.attendance, 1)],
                       f'{found.state}, {len(days)} attendance')

    def together(self, employee, *begin):
        """Both requests stand at a lock before either may go on: the Employee row, or (None) wherever the number of
        the first HR attendance holds them up."""
        gate = Other()
        try:
            gate.lock('Employee', employee) if employee else gate.lock_all('Series')
            calls = [start() for start in begin]
            wait_for_waiters(len(calls))
        finally:
            gate.end()
        return [call.result() for call in calls]

    # ----- two approvers -----

    def approvals(self):
        approve, many = API + 'review', API + 'review_many'

        name, = self.entries(1)
        bodies = [dict(name=name, decision='Approve', revision=self.entry(name).revision) for _ in range(2)]
        with lock_errors() as errors:
            answers = self.together(self.entry(name).employee, *[
                lambda who=who, body=body: who.decide(approve, body)
                for who, body in zip((self.one, self.two), bodies)])
        self.decided_once('both approve one entry', [name])
        self.check('both approve one entry: one is answered, the other is told to wait or is told the same',
                   any(a.status == 200 for a in answers) and all(a.status == 200 or a.sent_again for a in answers),
                   f'{answers} {[e[0] for e in errors]}')
        first = self.entry(name)
        for who, body, answer in zip((self.one, self.two), bodies, answers):
            if answer.status != 200:
                again = who.decide(approve, body).result()  # as the app sends it again
                self.check('both approve one entry: sent again, it is told that the entry changed',
                           again.changed, again)
        self.check('both approve one entry: the resend changed nothing', self.entry(name) == first)

        name, = self.entries(1)
        bodies = [dict(name=name, decision=word, revision=self.entry(name).revision) for word in ('Approve', 'Reject')]
        answers = self.together(self.entry(name).employee, *[
            lambda who=who, body=body: who.decide(approve, body) for who, body in zip((self.one, self.two), bodies)])
        first = self.entry(name)
        won = 0 if first.state == 'Approved' else 1
        again = (self.one, self.two)[1 - won].decide(approve, bodies[1 - won]).result()
        self.check('one approves, one rejects: one decision, by the one who was answered',
                   answers[won].status == 200 and answers[1 - won].status != 200
                   and first.reviewed_by == (self.one, self.two)[won].user, f'{first.state} {answers}')
        self.check('one approves, one rejects: the other is refused with a code the app knows',
                   again.changed, again)
        self.check('one approves, one rejects: the refusal changed nothing', self.entry(name) == first
                   and frappe.db.count('Attendance', {'employee': first.employee}) == (1 - won))

        names = self.entries(4)
        by_worker = sorted(names, key=lambda n: self.entry(n).employee)
        lists = [by_worker[:3], [by_worker[n] for n in (2, 1, 3, 0)]]  # 1 2 3 and 3 2 4 1
        bodies = [dict(names=[dict(name=n, revision=self.entry(n).revision) for n in names_], decision='Approve')
                  for names_ in lists]
        # In the order sent, one would hold worker 1 and the other worker 3 when they wait for the number; the first to
        # get it then needs the other's worker, and the other needs the number: a deadlock (P332, M2).
        with lock_errors() as errors:
            answers = self.together(None, *[
                lambda who=who, body=body: who.decide(many, body)
                for who, body in zip((self.one, self.two), bodies)])
        self.check('overlapping lists: no deadlock', 'deadlock' not in [e[0] for e in errors],
                   f'{answers} {[e[0] for e in errors]}')
        self.check('overlapping lists: one list is carried out, the other is done or sent again',
                   any(a.status == 200 for a in answers) and all(a.status == 200 or a.sent_again for a in answers))
        for who, body, answer in zip((self.one, self.two), bodies, answers):
            if answer.status != 200:
                again = who.decide(many, body).result()
                said = {row['name']: row['code'] for row in again.message['results']}
                self.check('overlapping lists: sent again, each entry is done or told as changed',
                           said == {n: 'changed' if n in lists[0] else 'done'
                                    for n in (row['name'] for row in body['names'])}, said)
        self.decided_once('overlapping lists', names)

        name, other = self.entries(2)
        body = dict(name=name, decision='Approve', revision=self.entry(name).revision,
                    request_id='rdb-' + secrets.token_hex(12))
        proof = self.one.signature(approve, body)
        answers = self.together(self.entry(name).employee, *[lambda: self.one.decide(approve, body, proof)] * 2)
        self.check('the same signature twice: one is carried out, the other waits or gets the first answer',
                   any(a.status == 200 and not a.message.get('repeated') for a in answers)
                   and all(a.status == 200 or a.sent_again for a in answers), answers)
        again = self.one.decide(approve, body, proof).result()
        self.check('the same signature twice: later it gets the first answer',
                   again.status == 200 and again.message.get('repeated') is True, again)
        for label, code, moved in (
                ('with the same request ID', 'request_id_mismatch', dict(body, name=other)),
                ('with its own request ID', 'signature_mismatch', dict(body, name=other, request_id='rdb-' + 'n' * 24))):
            got = self.one.decide(approve, moved, proof).result()
            self.check(f'the same signature for another entry {label} is refused',
                       got.code == code and self.entry(other).state == 'Submitted', got)
        self.decided_once('the same signature twice', [name])

        name, = self.entries(1)
        body = dict(name=name, decision='Approve', revision=self.entry(name).revision,
                    request_id='rdb-' + secrets.token_hex(12))
        gate = Other()
        try:
            gate.lock('Employee', self.entry(name).employee)
            calls = [self.one.decide(approve, body, self.one.signature(approve, body))]
            wait_for_waiters(1)
            calls.append(self.one.decide(approve, body, self.one.signature(approve, body)))
            wait_for_waiters(2)  # the second stands at the unique index of the request ID
        finally:
            gate.end()
        answers = [call.result() for call in calls]
        self.check('the same request ID twice: one is carried out, the other waits or gets the first answer',
                   answers[0].status == 200 and (answers[1].status == 200 or answers[1].code == 'in_progress'), answers)
        again = self.one.decide(approve, body, self.one.signature(approve, body)).result()
        self.check('the same request ID twice: the resend gets the first answer',
                   again.status == 200 and again.message.get('repeated') is True
                   and again.message['attendance'] == answers[0].message['attendance'], again)
        stranger = self.two.decide(approve, body, self.two.signature(approve, body)).result()
        self.check('the same request ID from another person is refused', stranger.code == 'request_id_used', stranger)
        self.decided_once('the same request ID twice', [name])
        self.check('the same request ID twice: it is kept once',
                   frappe.db.count(request_log.LOG, {'request_id': body['request_id']}) == 1)

    # ----- a supervisor's mark -----

    def marks(self):
        def begin(payload):
            return self.web.begin('/api/method/' + API + 'save_capture', body=dict(payload=payload),
                                  headers=self.marker.token)

        def kept(payload):
            frappe.db.commit()
            return (frappe.db.count(ENTRY, {'employee': payload['employee']}),
                    frappe.db.count(request_log.LOG, {'request_id': payload['capture_id']}))

        payload = self.mark(self.worker())
        frappe.db.commit()
        gate = Other()
        try:
            gate.lock('Employee', payload['employee'])
            calls = [begin(payload)]
            wait_for_waiters(1)
            calls.append(begin(payload))
            wait_for_waiters(2)
        finally:
            gate.end()
        answers = [call.result() for call in calls]
        self.check('one mark sent twice at once: one is carried out, the other waits or gets the first answer',
                   answers[0].status == 200 and (answers[1].status == 200 or answers[1].code == 'in_progress'), answers)
        again = begin(payload).result()
        self.check('one mark sent twice at once: the resend gets the first answer', again.status == 200
                   and again.message.get('repeated') is True and again.message['name'] == answers[0].message['name'], again)
        self.check('one mark sent twice at once: one entry, kept once', kept(payload) == (1, 1), kept(payload))

        first = self.mark(self.worker())
        second = dict(first, request_id=secrets.token_hex(16), capture_id=secrets.token_hex(16))
        frappe.db.commit()
        answers = self.together(first['employee'], lambda: begin(first), lambda: begin(second))
        won = [answer.status for answer in answers].index(200)
        lost = begin((first, second)[1 - won]).result()
        self.check('two marks of one worker at once: one is carried out, the other is not', answers[1 - won].status != 200,
                   answers)
        self.check('two marks of one worker at once: sent again, the other is refused', lost.status == 417, lost)
        self.check('two marks of one worker at once: one entry, kept under one ID',
                   sorted([kept(first), kept(second)]) == [(1, 0), (1, 1)], [kept(first), kept(second)])

    # ----- a blocked person -----

    def phones(self, user, count=2):
        """Registered phones of the person, and the order `person_block` takes them in."""
        for number in range(count):
            doc = frappe.get_doc(dict(doctype=admin_tools.PHONE, user=user, device_id=f'{self.token}-{number}-' + user[:40],
                                      state='Active', face_granted=1, attested_at=now_datetime(),
                                      last_contact=now_datetime()))
            doc.flags.field_service = True
            doc.insert(ignore_permissions=True)
        frappe.db.commit()
        return frappe.get_all(admin_tools.PHONE, filters={'user': user, 'state': ['!=', 'Revoked']}, pluck='name')

    def blocked(self, user, request_id=None):
        body = dict(user=user, reason=REASON, request_id=request_id or 'rdb-' + secrets.token_hex(12))
        return self.admin.decide(API + 'person_block', body)

    def block(self):
        person = self.key_phone('blocked', ['Field Attendance Approver'])
        site = frappe.get_doc('Field Site', self.site)
        site.append('members', dict(user=person.user, team_role='Approver', enabled=1))
        site.save(ignore_permissions=True)
        frappe.db.commit()
        person.sign_in()
        self.phones(person.user)
        approve, whoami = API + 'review', '/api/method/frappe.auth.get_logged_user'
        before, after = self.entries(2)
        sender = self.web.send('/api/method/' + API + 'send_token_issue', body={}, headers=person.token)
        sending = {send_token.HEADER: (sender.message or {}).get('token', '')}
        beat = '/api/method/' + API + 'request_status?request_id=' + 'x' * 20
        # Everything works before the block; otherwise a refusal after it would prove nothing.
        works = person.decide(approve, dict(name=before, decision='Approve',
                                            revision=self.entry(before).revision)).result()
        self.check('before the block the session, the token, the send-only token and the signature all work', all([
            self.web.send(whoami, 'GET', headers=person.cookies).message == person.user,
            self.web.send(whoami, 'GET', headers=person.token).message == person.user,
            self.web.send(beat, 'GET', headers=sending).status == 200, works.status == 200]), works)
        body = dict(name=after, decision='Approve', revision=self.entry(after).revision,
                    request_id='rdb-' + secrets.token_hex(12))
        kept = person.signature(approve, body)  # made before the block, sent after it

        # While the sign-in service records the suspension, a last call of the person puts the key back into the
        # server's memory, where it stays for KEY_CACHE_SECONDS.
        self.service.during_suspend = lambda: Call(lambda: self._remember(person.user)).result()
        answer = self.blocked(person.user).result()
        self.service.during_suspend = None
        self.check('the block answers done, step by step', answer.status == 200 and answer.message['code'] == 'done'
                   and all(s['outcome'] == 'done' for s in answer.message['steps'].values()), answer.message)
        self.check('the server still remembers the key while the next calls are made',
                   frappe.cache.get_value(signin_service._key_cache(person.user)) == {'spki': person.spki})

        # One answer for each way in, then every call of the app's own list.
        ways = {'the old session': person.cookies, 'the old app token': person.token,
                'the old send-only token': sending}
        for label, headers in ways.items():
            got = self.web.send(beat if headers is sending else whoami, 'GET', headers=headers)
            self.check(f'after the block {label} is refused', got.status in (401, 403), got)
        for label, sign_in, proof in (
                ('a signature made before the block', person.token, kept),
                ('a new signature of the old key, with the old token', person.token, None),
                ('a new signature of the old key, with the old session', {**person.cookies, **person.csrf}, None)):
            got = person.decide(approve, body, proof, sign_in).result()
            self.check(f'after the block {label} is refused', got.status in (401, 403), got)
        got = self.web.send('/api/method/frappe.integrations.oauth2.get_token', form={
            'grant_type': 'refresh_token', 'refresh_token': person.refresh, 'client_id': person.client})
        self.check('after the block the old token cannot be renewed', got.status in (400, 401, 403)
                   and 'access_token' not in got.body, got)
        got = self.web.send(f'/api/resource/{ENTRY}/{after}', 'GET', headers=person.token)
        self.check('after the block a record cannot be read', got.status in (401, 403), got)
        self.check('after the block the entry still waits', self.entry(after).state == 'Submitted')
        self.every_call(person)
        rows = frappe.get_all(admin_tools.PHONE, filters={'user': person.user}, pluck='state')
        self.check('after the block both face phones are revoked', rows == ['Revoked'] * 2, rows)
        self.check('after the block the send-only token is ended', frappe.get_all(
            send_token.DOCTYPE, filters={'user': person.user}, pluck='status') == ['Ended'])

    def _remember(self, user):
        frappe.init(self.web.site)
        frappe.connect()
        try:
            signin_service.phone_public_key(user)
        finally:
            frappe.destroy()

    def every_call(self, person):
        """Each of our own web calls that needs a sign-in, with the old token and with the old session."""
        import importlib
        let_in, asked = [], 0
        for module in ('custom_hr.api', 'custom_hr.face_api', 'team_tasks.api', 'phone_app.api', 'notifications.api'):
            path = 'erpnext_drive_integrations.' + module
            for name, fn in vars(importlib.import_module(path)).items():
                if getattr(fn, '__module__', None) != path or fn not in frappe.whitelisted or fn in frappe.guest_methods:
                    continue
                http = 'GET' if 'GET' in frappe.allowed_http_methods_for_whitelisted_func.get(fn, []) else 'POST'
                for headers in (person.token, {**person.cookies, **person.csrf}):
                    got = self.web.send(f'/api/method/{path}.{name}', http, headers=headers,
                                        body={} if http == 'POST' else None)
                    asked += 1
                    if got.status not in (401, 403):
                        let_in.append(f'{name} {got}')
        self.check('after the block every call of the app is refused', asked > 100 and not let_in,
                   let_in or f'{asked} calls')

    # ----- the database breaks the block half way -----

    def block_lock_error(self):
        """`changed`: another transaction changed a row since the block began, before the block came to it: the second
        phone called in, or the locked phone used its send-only token. `deadlock`: the block and another transaction
        wait for each other, at the second phone or at the log row (there the send-only token's own log row waits first,
        until the database's wait limit; so that case is tried once)."""
        for where, how in (('the second phone', 'changed'), ('the send-only token', 'changed'),
                           ('the second phone', 'deadlock'), ('the log row', 'deadlock')):
            person = self.key_phone('half-' + secrets.token_hex(2), ['Field Attendance Approver'])
            frappe.db.commit()
            person.sign_in()
            phones = self.phones(person.user)
            issued = self.web.send('/api/method/' + API + 'send_token_issue', body={}, headers=person.token)
            assert issued.status == 200, issued
            request_id, label = 'rdb-' + secrets.token_hex(12), f'a lock error ({how}) at {where}'
            self._undone_block(label, person, phones, request_id, where, how)
            if where != 'the log row':
                self._undone_block(label + ', again at the resend', person, phones, request_id, where, how)
            again = self.blocked(person.user, request_id).result()
            frappe.db.commit()
            now = frappe.get_all(admin_tools.PHONE, filters={'user': person.user}, pluck='state')
            tokens = frappe.get_all(send_token.DOCTYPE, filters={'user': person.user}, pluck='status')
            self.check(f'{label}: the same request sent again finishes the block',
                       again.status == 200 and again.message['code'] == 'done' and now == ['Revoked'] * 2
                       and tokens == ['Ended'], f'{again} {again.message and again.message.get("steps")} {now} {tokens}')
            last = self.blocked(person.user, request_id).result()
            self.check(f'{label}: after that the first answer is kept, and it is done once', last.status == 200
                       and last.message.get('repeated') is True and self._blocks(person.user) == 1, last)

    def _blocks(self, user):
        frappe.db.commit()
        return frappe.db.count('Activity Log', {'subject': f'{admin_tools.RECORD}: {user} blocked'[:140]})

    def _undone_block(self, label, person, phones, request_id, where, how):
        (first, second), other, waiting, met = phones, Other(), [], []
        if how == 'deadlock':
            if where == 'the log row':
                other.lock_all('Activity Log')
            else:
                other.lock(admin_tools.PHONE, second)
            other.weigh()

        def meet():
            """The block holds the first phone's row now."""
            met.append(where)
            if how == 'deadlock':
                waiting.append(Call(lambda: other.lock(admin_tools.PHONE, first)))
                return wait_for_waiters(1)
            if where == 'the second phone':
                other.sql(f'UPDATE `tab{admin_tools.PHONE}` SET last_contact=NOW(6) WHERE name=%s', (second,))
            else:
                other.sql(f'UPDATE `tab{send_token.DOCTYPE}` SET last_used_at=NOW(6) WHERE user=%s', (person.user,))
            other.connection.commit()

        module, name = {'the second phone': (face_phone, 'revoke'), 'the send-only token': (send_token, 'end'),
                        'the log row': (admin_tools, 'record')}[where]
        real = getattr(module, name)

        def meet_first(*args, **kwargs):
            if not met and (where != 'the second phone' or args[0] == second):
                meet()
            return real(*args, **kwargs)
        try:
            with patch.object(module, name, meet_first), lock_errors() as errors:
                answer = self.blocked(person.user, request_id).result()
            for call in waiting:
                call.result()
        finally:
            other.end()
        third = Other()  # what is really in the database
        try:
            states = dict(third.sql(f'SELECT name, state FROM `tab{admin_tools.PHONE}` WHERE user=%s', (person.user,)))
            log = third.sql('SELECT COUNT(*) FROM `tabActivity Log` WHERE subject LIKE %s',
                            (f'%{person.user} blocked%'[:140],))[0][0]
            token = third.sql(f'SELECT status FROM `tab{send_token.DOCTYPE}` WHERE user=%s', (person.user,))[0][0]
            keeps = third.sql(f'SELECT outcome FROM `tab{request_log.LOG}` WHERE request_id=%s', (request_id,))
        finally:
            third.end()
        said = ((answer.message or {}).get('steps') or {}) if isinstance(answer.message, dict) else {}
        named = (said.get('face_phones') or {}).get('phones') or []
        suspended = 'app_keys_suspension' in self.service.people[person.user]['attributes']
        old = self.web.send('/api/method/frappe.auth.get_logged_user', 'GET', headers=person.token)
        print('     ', json.dumps({
            'case': label, 'errors': [e[0] for e in errors], 'status': answer.status,
            'answered': {'code': answer.code, **{step: value.get('outcome') for step, value in said.items()}},
            'phones answered as revoked': len(named), 'phones really revoked': list(states.values()).count('Revoked'),
            'suspended at the sign-in service': suspended, 'old token now': repr(old), 'send-only token': token,
            'log rows': log, 'answer kept': bool(keeps)}))
        self.check(f'{label}: it really happened', any(e[0] == ('record changed' if how == 'changed' else 'deadlock')
                                                     for e in errors))
        self.check(f'{label}: a phone answered as revoked is revoked', all(states[name] == 'Revoked' for name in named))
        self.check(f'{label}: "done" only when it is', answer.code != 'done' or (
            set(states.values()) == {'Revoked'} and log == 1))
        self.check(f'{label}: it is answered in_progress, and the database holds nothing of it', answer.status == 409
                   and answer.code == 'in_progress' and set(states.values()) == {'Active'} and token == 'Live'
                   and not log and not keeps, answer)
        self.check(f'{label}: the person is out all the same', suspended and old.status in (401, 403), old)

    # ----- the request log's own row after a lock error -----

    def own_row(self):
        """`request_log.once` on its own connection, with an action that swallows the error, as many helpers do: twice
        with an error, then without one."""
        for how in ('changed', 'deadlock'):
            holder = self.key_phone('row-' + secrets.token_hex(2), ['Field Attendance Approver'])
            first, second = self.phones(holder.user)
            used = []
            request_id, reads, cue_id = 'rdb-' + secrets.token_hex(12), [], secrets.token_hex(12)
            cue, challenge = presence._cue_key(cue_id), face_phone._challenge_key(holder.user, cue_id)
            frappe.cache.set_value(cue, {'user': holder.user, 'cue': 'blink', 'at': int(time.time())}, expires_in_sec=60)
            frappe.cache.set_value(challenge, face_crypto.b64(b'x' * 32), expires_in_sec=60)

            def once(collide):
                def row(tail=''):
                    return len(frappe.db.sql(f'SELECT name FROM `tab{request_log.LOG}` WHERE request_id=%s{tail}',
                                             (request_id,)))

                def action():
                    used.append((bool(presence.take_cue(cue_id)), face_phone._take_challenge(holder.user, cue_id) == b'x' * 32))
                    seen = {'before': row()}
                    frappe.db.set_value(admin_tools.PHONE, first, 'last_contact', now_datetime())
                    if collide:
                        other = Other()
                        try:
                            if how == 'changed':
                                other.sql(f'UPDATE `tab{admin_tools.PHONE}` SET last_contact=NOW(6) WHERE name=%s', (second,))
                                other.connection.commit()
                            else:
                                other.lock(admin_tools.PHONE, second)
                                other.weigh()
                                waiting = Call(lambda: other.lock(admin_tools.PHONE, first))
                                wait_for_waiters(1)
                            try:
                                frappe.db.set_value(admin_tools.PHONE, second, 'last_contact', now_datetime())
                            except frappe.QueryDeadlockError as error:
                                seen['error'] = LOCK_ERRORS[error.args[0].args[0] if isinstance(
                                    error.args[0], Exception) else error.args[0]]
                            seen['plain'], seen['plain again'] = row(), row()
                            if how == 'deadlock':
                                waiting.result()
                        finally:
                            other.end()
                        seen['locking'] = row(' FOR UPDATE')
                        frappe.db.set_value(admin_tools.PHONE, first, 'last_contact', now_datetime())  # it goes on
                        seen['plain after a later write'] = row()
                    reads.append(seen)
                    return {'code': 'done'}
                frappe.init(self.web.site, force=True)
                frappe.connect()
                try:
                    answer = request_log.once('real_database_check', request_id, action, content={})
                    frappe.db.commit()
                    return answer
                except frappe.DuplicateEntryError:
                    code = frappe.local.response.get('code')
                    frappe.db.rollback()
                    return {'code': code}
                finally:
                    frappe.destroy()
            answers = [Call(lambda collide=collide: once(collide)).result() for collide in (True, True, False, False)]
            print('     ', json.dumps({'case': f'own row after a lock error ({how})', 'reads': reads,
                                       'answers': [(a['code'], bool(a.get('repeated'))) for a in answers]}))
            gone = {'before': 1, 'error': 'record changed' if how == 'changed' else 'deadlock', 'plain': 0,
                    'plain again': 0, 'locking': 0, 'plain after a later write': 0}
            self.check(f'own row ({how}): there before the error, and no read finds it after, at both tries',
                       reads == [gone, gone, {'before': 1}], reads)
            self.check(f'own row ({how}): in_progress twice, then done, then the kept answer',
                       [(a['code'], bool(a.get('repeated'))) for a in answers]
                       == [('in_progress', False)] * 2 + [('done', False), ('done', True)], answers)
            frappe.local.cache.clear()
            left = [bool(frappe.cache.get_value(key)) for key in (cue, challenge)]
            self.check(f'own row ({how}): the cue and the challenge are there for each resend, and used up once it is done',
                       used == [(True, True)] * 3 and left == [False, False], f'{used} {left}')


# Each part, and how many of its calls a lock error undoes.
PARTS = {'approvals': 0, 'marks': 0, 'block': 0, 'block_lock_error': 7, 'own_row': 4}


def run(site=None, only=None):
    """All parts, or the one of `PARTS` that `only` names."""
    require_test_site(site)
    frappe.set_user('Administrator')
    with only_run() as file:
        _clean(file)  # what a run that was killed left
        this = Run()
        try:
            with journal(file), nobody_told() as kept_back, own_connections(), \
                    patch.object(signin_service, 'client', lambda: this.service):
                try:
                    this.make()
                    for part, expected in PARTS.items():
                        if only in (None, part):
                            with undone() as answered:
                                getattr(this, part)()
                            frappe.db.commit()  # a new snapshot for the next part
                            this.check(f'{part}: a call is answered as undone just where a lock error undid it',
                                       len(answered) == expected, f'{len(answered)} of {expected}')
                finally:  # a request still under way is written down and told to nobody too
                    Other.end_all()
                    Call.end_all()
            print('      not sent to anyone:', dict(kept_back))
        finally:
            frappe.set_user('Administrator')
            left = _clean(file)
    this.check('nothing of the run is left', not left, left)
    print('REAL_DATABASE_' + ('FAULTS' if this.faults else 'PASS'), len(this.checks), 'passed,', len(this.faults), 'failed')
    if this.faults:
        raise SystemExit('; '.join(this.faults))  # not an Exception: Bench would hide that behind an error of its own
