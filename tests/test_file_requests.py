"""File requests (P397): the real modules of `file_links` on the small Frappe of `test_phone_signup`, a mail server's
JMAP side and a virus scanner that answer on 127.0.0.1, and Frappe's mail queue stood in for at `QueueBuilder`.

These checks fail if a request goes out for a forged, unknown, spam, automatic or own mail; if a sender is believed
about the server's checks; if a mail is answered twice or two machines go on answering each other; if more than the
allowed number go out in a day; if an upload link, a code or a ticket works for another request, after its time or
after too many tries; if a program, a locked archive or an infected file is kept; if one of our recipients is not told,
an outside one is, or a blind copy is named; if the file opens for a guest, a customer or a wrong link, or an opening
leaves no row; if anything is changed or deleted before the mail archive's time; or if anything happens while the
switch is off.
"""
import ast
import http.server
import io
import json
import os
import re
import shutil
import socketserver
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_phone_signup as base  # noqa: E402  (the small Frappe; imported as a module, so its tests run once, there)

from erpnext_drive_integrations.custom_hr import mail_reach  # noqa: E402
from erpnext_drive_integrations.file_archive.kinds import links  # noqa: E402
from erpnext_drive_integrations.www import received_file  # noqa: E402
from erpnext_drive_integrations.file_links import (file_requests, guards, incoming, intake, kept_files, mail_arrivals, mail_boxes, old_files,  # noqa: E402
                                                   public, request_mail, request_public, request_rules as asks, rules, service)

fake = base.fake
APP = ROOT / 'erpnext_drive_integrations'
OURS = ('ravi@example.com', 'priya@example.com', 'blind@example.com')
SENDER, STRANGER, CUSTOMER = 'vendor@supplier.example', 'new@stranger.example', 'customer@example.net'
KEY = 'k' * 43
LINK = 'https://we.tl/t-AbCdEf1234'
TYPES = (asks.DOCTYPE, asks.EVENT, asks.KEPT, asks.WRITTEN)
MAILS, COMMITS = [], []


def _checked(original):
    def run(self, ignore_permissions=False):
        if self.doctype in TYPES:
            assert getattr(self.flags, 'file_requests_service', False), 'changed around the service'
            assert not (self.doctype == asks.EVENT and self._d.get('name')), 'a row of the trail is changed'
            self.flags.signup_service = True
        return original(self, ignore_permissions)
    return run


def _delete(self, ignore_permissions=False, delete_permanently=False):
    if self.doctype in TYPES:
        assert getattr(self.flags, 'file_requests_over', False), 'deleted before its time'
    base.TABLES[self.doctype].pop(self.name)


class QueueBuilder:
    """Frappe's own, as far as our subclass touches it: the headers it sets on the built mail."""

    def __init__(self, **values):
        self.values = values
        self.reply_to = values.get('reply_to')

    def process(self, send_now=False):
        class Built:
            headers = {}
            reply_to = None

            def set_header(self, name, value):
                self.headers[name] = value

            def set_in_reply_to(self, value):
                self.headers['In-Reply-To'] = value

            def validate_reply_to(self):
                self.reply_to = 'changed@example.com'
        mail = Built()
        mail.headers = {}
        self.set_thread_headers(mail)
        mail.validate_reply_to()
        MAILS.append(dict(self.values, now=send_now, reply_to=mail.reply_to, headers=mail.headers))
        row = QueueRow(MAILS[-1])
        if send_now:
            row.send()
        return row


class QueueRow:
    """A row of Frappe's Email Queue: a failed or held one stays `Not Sent`, and Frappe's own job sends it later."""
    works = 'yes'       # 'no': the mail server refuses; 'held': the queue is suspended

    def __init__(self, mail):
        self.mail, self.name = mail, f"queue-{len(base.TABLES.setdefault('Email Queue', {})) + 1}"
        base.TABLES['Email Queue'][self.name] = {'name': self.name, 'status': 'Not Sent', 'to': mail['recipients']}

    def send(self):
        self.mail['now'] = True
        if QueueRow.works == 'held':
            return
        fake.db.commit()        # `claim` commits, so every lock is free from here on
        if QueueRow.works != 'yes':
            raise OSError('refused')
        QueueRow.meanwhile()
        base.TABLES['Email Queue'][self.name]['status'] = 'Sent'

    @staticmethod
    def meanwhile():
        pass


queue = types.ModuleType('frappe.email.doctype.email_queue.email_queue')
queue.QueueBuilder = QueueBuilder


class Scanner(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    silent = False
    pings = scans = 0

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            command = b''
            while not command.endswith(b'\0'):
                command += self.rfile.read(1)
            if command == b'zPING\0':
                self.server.pings += 1
                return self.server.silent or self.wfile.write(b'PONG\0')
            assert command == b'zINSTREAM\0'
            self.server.scans += 1
            content = b''
            while size := int.from_bytes(self.rfile.read(4), 'big'):
                content += self.rfile.read(size)
            if not self.server.silent:
                self.wfile.write(b'stream: Test-Virus FOUND\0' if b'VIRUS' in content else b'stream: OK\0')


def setUpModule():
    # As they are now, not at the import: other test files put checks of their own there too.
    global scanner, site, _save, _insert
    _save, _insert = base.Doc.save, base.Doc.insert
    base.Doc.save, base.Doc.insert = _checked(_save), _checked(_insert)
    base.Doc.delete, base._doc_delete = _delete, base.Doc.delete
    for name in ('frappe.email', 'frappe.email.doctype', 'frappe.email.doctype.email_queue'):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules[queue.__name__] = queue
    scanner = Scanner(('127.0.0.1', 0), Scanner.Handler)
    threading.Thread(target=scanner.serve_forever, daemon=True).start()
    site = tempfile.mkdtemp(prefix='p397-')
    mock.patch.object(fake, 'get_site_path', lambda *parts: os.path.join(site, *parts)).start()
    mock.patch.object(fake.db, 'get_singles_dict', lambda doctype, cast=False: {
        k: str(v) for k, v in base.TABLES.get(doctype, {}).get(doctype, {}).items() if v is not None}).start()
    mock.patch.object(incoming, 'SCANNER_HOST', '127.0.0.1').start()
    mock.patch.object(base.DB, 'has_column', lambda self, doctype, column: True, create=True).start()
    mock.patch.object(incoming, 'SCANNER_PORT', scanner.server_address[1]).start()


def tearDownModule():
    base.Doc.save, base.Doc.insert, base.Doc.delete = _save, _insert, base._doc_delete
    del base._doc_delete
    mock.patch.stopall()
    fake.cache.__dict__.pop('set', None)
    scanner.shutdown()
    scanner.server_close()
    shutil.rmtree(site, ignore_errors=True)


def user(name, kind='System User', enabled=1, **more):
    base.TABLES['User'][name] = dict({'name': name, 'email': name, 'full_name': name.split('@')[0].title(),
                                      'enabled': enabled, 'user_type': kind}, **more)


def setup(feature=True):
    base.reset()
    MAILS.clear()
    QueueRow.works = 'yes'
    scanner.silent = False
    shutil.rmtree(os.path.join(site, 'private'), ignore_errors=True)
    fake.conf['cloud_features'] = {'file_links': True, 'file_requests': feature}
    for name in TYPES:
        base.TABLES[name] = {}
    base.TABLES.setdefault('User', {})
    base.TABLES.setdefault('Employee', {})
    base.TABLES[rules.SETTINGS_DOCTYPE] = {rules.SETTINGS_DOCTYPE: {'company_mail_domains': 'example.com'}}
    for name in OURS:
        user(name)
    user(CUSTOMER, 'Website User')
    base.as_user(OURS[0])
    fake.cache.set = lambda key, value, ex=None, nx=False: True
    hosts = mock.patch.object(asks, 'file_hosts', lambda path=None: frozenset({'we.tl', 'drive.google.com'}))
    hosts.start()
    return hosts


def raw_mail(sender=SENDER, to=(OURS[0],), cc=(), ident='first@supplier.example', text=f'Here it is: {LINK}', html=None,
             subject='Plan', files=(), **headers):
    mail = EmailMessage()
    mail['From'], mail['To'], mail['Subject'] = sender, ', '.join(to), subject
    if cc:
        mail['Cc'] = ', '.join(cc)
    if ident:
        mail['Message-ID'] = f'<{ident}>'
    for name, value in headers.items():
        mail[name.replace('_', '-')] = value
    mail.set_content(text)
    if html:
        mail.add_alternative(html, subtype='html')
    for name, content in files:
        mail.add_attachment(content, maintype='application', subtype='octet-stream', filename=name)
    return mail.as_bytes()


def raw_slip(sender=SENDER, to=(OURS[0],), ident='first@supplier.example', dmarc='pass', spam='0', dkim=(), user='',
             envelope=None, key=KEY, script_key=KEY):
    text = asks.slip_text(script_key)
    for name, value in (('env.authenticated_as', user), ('env.dmarc.result', dmarc), ('env.spam.is_spam', spam),
                        ('envelope.from', sender if envelope is None else envelope), ('envelope.to', '\r\n'.join(to)),
                        ('env.dkim.domains', '\r\n'.join(dkim)), ('header.from[*].addr[*]', sender),
                        ('header.message-id', ident)):
        text = text.replace('${' + name + '}', value)
    mail = EmailMessage()
    mail['Subject'], mail['From'], mail['To'] = asks.SLIP_SUBJECT, 'server@example.com', 'intake@example.com'
    mail.set_content(text)
    return mail.as_bytes()


def arrive(people=(OURS[0],), slip=None, run=None, **more):
    """One mail with its slip, as the mailbox hands them over; answers its record."""
    ident = more.setdefault('ident', 'first@supplier.example')
    sender = more.setdefault('sender', SENDER)
    more.setdefault('to', people[:1])
    mail = asks.read_mail(raw_mail(**more), asks.file_hosts())
    given = asks.read_slip(raw_slip(**dict({'sender': sender, 'to': people, 'ident': ident}, **(slip or {}))), KEY)
    done = file_requests.arrived(mail, [given], timedelta(0), run)
    rows = [r for r in base.TABLES[asks.DOCTYPE].values() if r['mail_id'] == ident]
    return (rows[0] if rows else None), done


def know(ours=OURS[0], outside=SENDER):
    file_requests.remember_written(ours, outside)


def token():
    """The secret of the newest request, from the mail to the sender."""
    return re.findall(r'/file-request#([A-Za-z0-9_-]{43})"', next(
        m['message'] for m in reversed(MAILS) if '/file-request#' in m['message']))[0]


def link_in(mail):
    """The id of a kept file, from the only place that has it: the mail to one of ours."""
    return re.search(r'/received-file\?id=([A-Za-z0-9_-]{43})', mail['message']).group(1)


def the_code():
    return re.findall(r'code is (\d{6})', MAILS[-1]['message'])[0]


def upload(secret, content=b'%PDF-1.7 plan', name='Plan.pdf'):
    assert request_public.open_link(secret) == {'ok': True}
    right = request_public.confirm(secret, the_code())
    assert right['ok'], right
    for at in range(0, len(content), 5):
        sent = file_requests.part(secret, right['ticket'], str(at), content[at:at + 5])
        assert sent['ok'], sent
    return file_requests.finish(secret, right['ticket'], name, str(len(content)))


def kinds(request=None):
    return [e['kind'] for e in base.TABLES[asks.EVENT].values() if request in (None, e['request'])]


def transactions(case):
    """Give the small Frappe real transactions: a rollback puts the records back to the last commit."""
    names = (*TYPES, 'Email Queue')
    kept = [None]

    def copy():
        kept[0] = {n: {k: dict(r) for k, r in base.TABLES.get(n, {}).items()} for n in names}

    def commit():
        copy()
        fake.db.after_rollback.calls.clear()
        fake.db.after_commit.run()

    def rollback(save_point=None):
        base.TABLES.update({n: {k: dict(r) for k, r in rows.items()} for n, rows in kept[0].items()})
        fake.db.after_commit.calls.clear()
        fake.db.after_rollback.run()
    copy()
    for name, value in (('commit', commit), ('rollback', rollback)):
        patch = mock.patch.object(fake.db, name, value)
        patch.start()
        case.addCleanup(patch.stop)


class Boxes:
    """The mail server's list: accounts, mailing lists and domains, as its administration answers them."""

    def __init__(self):
        self.accounts, self.lists, self.away, self.count = {}, [], False, 0
        self.domains = [{'id': 'd1', 'name': 'example.com', 'aliases': {'example.org': True}, 'catchAllAddress': None}]

    def add(self, address, days=-100, aliases=(), kind='User'):
        self.count += 1
        born = datetime.fromtimestamp(time.time() + days * 86400, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.accounts[address] = {
            'id': f'a{self.count}', '@type': kind, 'name': address.partition('@')[0], 'emailAddress': address, 'domainId': 'd1',
            'createdAt': born, 'aliases': [{'enable': True, 'name': n, 'domainId': 'd1'} for n in aliases], 'memberGroupIds': {}}
        self.changed()

    def joins(self, address, *groups):
        self.accounts[address]['memberGroupIds'] = {self.accounts[g]['id']: True for g in groups}
        self.changed()

    @staticmethod
    def changed():
        fake.cache.delete_value(mail_boxes.CACHE)

    def ask(self):
        if self.away:
            raise OSError('away')
        return json.loads(json.dumps([list(self.accounts.values()), self.lists, self.domains]))


def mail_server(case):
    """Everybody of ours has a mailbox; their login is their address."""
    found = Boxes()
    for person in OURS:
        found.add(person)
    for asked in (mock.patch.object(mail_boxes, '_ask', lambda: found.ask()), mock.patch.object(mail_reach, 'signin_login', lambda user: None)):
        asked.start()
        case.addCleanup(asked.stop)
    case.addCleanup(found.changed)
    return found


def stored():
    folder = os.path.join(site, 'private', 'file_requests')
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class Case(unittest.TestCase):
    feature = True

    def setUp(self):
        self.addCleanup(setup(self.feature).stop)
        clock = mock.patch.object(file_requests, 'utc_now', lambda: base.NOW[0] - timedelta(hours=5, minutes=30), create=True)
        clock.start()
        self.addCleanup(clock.stop)
        self.boxes = mail_server(self)

    def alerts(self, enabled=True):
        api = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        api.DOCTYPE, rows, told = 'System Alert', base.TABLES.setdefault('System Alert', {}), []
        rows.clear()
        self.addCleanup(rows.clear)
        api.enabled = lambda: enabled
        api.validate = lambda body: body

        def upsert(source, alert):
            told.append((alert['key'], alert['state']))
            key = f"{source}:{alert['key']}"
            rows[key] = {'name': key, 'alert_key': key, 'status': 'Open' if alert['state'] == 'open' else 'Resolved',
                         'detail': alert['detail']}
        api.upsert = upsert
        patch = mock.patch.dict(sys.modules, {api.__name__: api})
        patch.start()
        self.addCleanup(patch.stop)
        return rows, told


# ---------- the rules ----------

class Links(unittest.TestCase):
    HOSTS = frozenset({'we.tl', 'drive.google.com', 'mega.nz'})

    def test_a_link_to_a_file_service_and_what_only_looks_like_one(self):
        for href in ('https://we.tl/t-1', 'http://WE.TL/x', 'https://a.b.mega.nz/file', 'https://drive.google.com:443/d/1',
                     'https://we.tl./x'):
            self.assertTrue(asks.file_host(href, self.HOSTS), href)
        for href in ('https://notwe.tl/x', 'https://we.tl.evil.example/', 'https://google.com/', 'ftp://we.tl/x',
                     'https://we.tl\\@evil.example', 'javascript:alert(1)', '', None, 'https://[bad', 'https://evil.example/we.tl'):
            self.assertIsNone(asks.file_host(href, self.HOSTS), href)
        self.assertIsNone(asks.file_host('https://user:pw@evil.example/we.tl', self.HOSTS))

    def test_the_list_is_read_from_the_shared_file_and_its_absence_means_no_hosts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'web_never.json'
            path.write_text(json.dumps({'version': 1, 'hosts': {'mail': ['mail.example'], 'transfer': ['we.tl'],
                                                                'storage': ['Mega.nz'], 'social': ['social.example']}}))
            self.assertEqual(asks.file_hosts(path), {'we.tl', 'mega.nz'})
            path.write_text('not json')
            self.assertEqual(asks.file_hosts(path), frozenset())
        self.assertEqual(asks.file_hosts(Path(folder) / 'gone.json'), frozenset())

    def test_links_in_text_and_html(self):
        found = asks.links_in(f'See ({LINK}). Or <https://mega.nz/file/a#b>')
        self.assertEqual(found[1], [LINK, 'https://mega.nz/file/a#b'])
        page = f'<a href="{LINK}?a=1&amp;b=2">here</a> https://mega.nz/x <img src="https://we.tl/pixel">'
        self.assertEqual(asks.links_in(page, True), ([LINK + '?a=1&b=2', 'https://mega.nz/x'],) * 2)

    def test_a_share_link_of_a_service_a_company_may_work_with_itself(self):
        for href in ('https://acme.sharepoint.com/:x:/s/Site/Eabc?e=1', 'https://acme-my.sharepoint.com/%3Ab%3A/g/personal/a/E1',
                     'https://acme-my.sharepoint.com/:f:/r/x', 'https://acme-my.sharepoint.com/personal/a_b/Documents/x.pdf',
                     'https://acme.sharepoint.com/sites/x/_layouts/15/guestaccess.aspx?share=1',
                     'https://workdrive.zohoexternal.com/external/3iW-Ocg', 'https://workdrive.zoho.in/file/abc',
                     'https://acme.egnyte.com/dl/6a7IL', 'https://acme.sharefile.com/d-s12'):
            self.assertTrue(asks.file_host(href, frozenset()), href)
        for href in ('https://acme.sharepoint.com/', 'https://acme.sharepoint.com/sites/Team/SitePages/Home.aspx',
                     'https://acme.sharepoint.com/sites/personal/x', 'https://sharepoint.com.evil.example/:x:/s/a',
                     'https://workdrive.zoho.com/home', 'https://www.egnyte.com/pricing', 'https://www.sharefile.com/',
                     'https://evil.example/:x:/s/a'):
            self.assertIsNone(asks.file_host(href, frozenset()), href)

    def test_every_host_of_our_own_list_can_go_into_the_mail_server_s_script(self):
        for host in asks.SHARED_HOSTS:
            self.assertRegex(host, r'^[a-z0-9-]+(\.[a-z0-9-]+)+$')
            self.assertTrue(asks.SHARED_HOSTS[host])

    def new(self, content, is_html=False):
        found, new = asks.links_in(content, is_html)
        self.assertIn(LINK, found, 'a person can still ask')
        return LINK in new

    def test_a_link_in_a_quote_a_signature_or_an_older_mail_is_not_new(self):
        for text in (f'Hello,\nhere: {LINK}\nRegards\nVendor', f'Thanks for the call. Files:\n\n{LINK}\n',
                     f'> old question\n{LINK}', f'De: is no header here {LINK}',
                     f'{LINK}\nRegards\n> {LINK}'):
            self.assertTrue(self.new(text), text)
        for text in (f'ok\n> {LINK}', f'ok\n-- \nVendor\n{LINK}', f'ok\nBest regards,\nVendor\nBrochure: {LINK}',
                     f'ok\nOn Fri, 1 Jan 2027 at 10:00, Ravi <ravi@example.com> wrote:\n{LINK}',
                     f'ok\nOn Fri, 1 Jan 2027 at 10:00, Ravi\n<ravi@example.com> wrote:\n\n{LINK}',
                     f'ok\n-----Original Message-----\n{LINK}', f'ok\n---------- Forwarded message ---------\n{LINK}',
                     f'ok\n________________________________\n{LINK}', f'ok\nFrom: Ravi <ravi@example.com>\nSent: x\n{LINK}',
                     f'ok\nSent from my phone\n{LINK}', f'ok\nThanks & Regards\n{LINK}'):
            self.assertFalse(self.new(text), text)

    def test_the_same_in_a_page(self):
        link = f'<a href="{LINK}">Plan</a>'
        for page in (f'<p>Here: {link}</p><p>Regards</p>', f'<blockquote>old</blockquote><p>{link}</p>',
                     f'<div>Hi<br>{link}<br></div><div class="gmail_quote">old</div>',
                     f'<style>.gmail_quote{{}}</style><p>Hi <img src="x"> {link}'):
            self.assertTrue(self.new(page, True), page)
        for page in (f'<p>ok</p><blockquote type="cite"><p>{link}</p></blockquote>',
                     f'ok<div class="gmail_quote"><div>x</div><div>{link}</div></div>',
                     f'ok<div data-x="1" class="a gmail_signature">{link}</div>', f'ok<div id="Signature"><p>{link}</p></div>',
                     f'ok<div id="appendonsend"></div><hr><div>{link}</div>',
                     f'ok<div id="divRplyFwdMsg"><b>From:</b> Ravi</div><div>{link}</div>',
                     f'ok<div style="border-top:solid #E1E1E1"><b>From:</b> Ravi &lt;r@example.com&gt;<br></div>{link}',
                     f'ok<p>Best regards,<br>Vendor</p>{link}', f'ok <a href="{LINK}"><img src="logo.png"></a>'):
            self.assertFalse(self.new(page, True), page)

    def test_a_page_of_very_many_tags_is_read_at_once(self):
        started = time.monotonic()
        for page in ('<div>x' * 40000, '<b>x</b>' * 40000, '<i>' * 40000 + '</u>' * 40000, 'on ' * 80000):
            asks.links_in(page, True)
        self.assertLess(time.monotonic() - started, 20)

    def test_a_quote_that_only_one_form_of_the_mail_marks_is_a_quote(self):
        mail = EmailMessage()
        mail['From'], mail['Message-ID'] = SENDER, '<a@b.example>'
        mail.set_content(f'ok {LINK} https://mega.nz/x')
        mail.add_alternative(f'ok https://mega.nz/x <blockquote>{LINK}</blockquote>', subtype='html')
        got = asks.read_mail(mail.as_bytes(), self.HOSTS)
        self.assertEqual((got.links, got.new_links), ([LINK, 'https://mega.nz/x'], ['https://mega.nz/x']))

    def test_the_links_of_a_mail_attached_to_a_mail_are_old(self):
        inner, mail = EmailMessage(), EmailMessage()
        inner['From'], inner['Message-ID'] = 'x@y.example', '<i@b.example>'
        inner.set_content(LINK)
        mail['From'], mail['Message-ID'] = SENDER, '<a@b.example>'
        mail.set_content('see the mail')
        mail.add_attachment(inner)
        got = asks.read_mail(mail.as_bytes(), self.HOSTS)
        self.assertEqual((got.links, got.new_links), ([LINK], []))

    def test_a_mail_is_read_with_its_files_but_not_its_pictures(self):
        mail = EmailMessage()
        mail['From'], mail['Message-ID'] = SENDER, '<a@b.example>'
        mail.set_content('x')
        mail.add_attachment(b'1', maintype='application', subtype='pdf', filename='plan.pdf')
        mail.add_attachment(b'2', maintype='image', subtype='png', filename='logo.png', cid='<logo>')
        mail.add_attachment(b'3', maintype='application', subtype='pkcs7-signature', filename='smime.p7s')
        got = asks.read_mail(mail.as_bytes(), self.HOSTS)
        self.assertEqual([a.name for a in got.attached], ['plan.pdf'])
        self.assertEqual(asks.content_of(got.attached[0]), b'1')

    def test_a_mail_that_names_two_senders_has_none(self):
        self.assertIsNone(asks.read_mail(raw_mail(sender=f'{SENDER}, boss@example.com'), self.HOSTS).sender)
        doubled = raw_mail().replace(b'Subject:', b'From: boss@example.com\nSubject:', 1)
        self.assertIsNone(asks.read_mail(doubled, self.HOSTS).sender)

    def test_what_a_machine_sends(self):
        for headers in ({'Auto_Submitted': 'auto-replied'}, {'Auto_Submitted': 'auto-generated; x=1'},
                        {'Precedence': 'bulk'}, {'Precedence': 'List'}, {'List_Id': '<x.example>'},
                        {'List_Unsubscribe': '<https://x.example>'}, {'X_Auto_Response_Suppress': 'OOF, AutoReply'},
                        {'X_Autoreply': 'yes'}):
            self.assertTrue(asks.read_mail(raw_mail(**headers), self.HOSTS).automatic, headers)
        for address in ('noreply@x.example', 'No-Reply@x.example', 'do_not_reply@x.example', 'mailer-daemon@x.example',
                        'invoices-noreply@x.example', 'bounces+abc@x.example'):
            self.assertTrue(asks.read_mail(raw_mail(sender=address), self.HOSTS).automatic, address)
        self.assertFalse(asks.read_mail(raw_mail(Auto_Submitted='no'), self.HOSTS).automatic)
        self.assertFalse(asks.read_mail(raw_mail(sender='bouncer@x.example'), self.HOSTS).automatic)


class Slips(unittest.TestCase):
    def test_a_slip_says_what_the_server_said(self):
        slip = asks.read_slip(raw_slip(to=OURS, dkim=('supplier.example', 'other.example')), KEY)
        self.assertEqual(slip.to, list(OURS))
        self.assertEqual((slip.user, slip.dmarc, slip.spam, slip.sender, slip.id),
                         ('', 'pass', '0', SENDER, 'first@supplier.example'))
        self.assertEqual(slip.dkim, ['supplier.example', 'other.example'])

    def test_only_the_server_knows_the_secret(self):
        self.assertIsNone(asks.read_slip(raw_slip(script_key='x' * 43), KEY))
        self.assertIsNone(asks.read_slip(raw_slip(), ''))
        self.assertIsNone(asks.read_slip(raw_mail(subject=asks.SLIP_SUBJECT), KEY))

    def test_a_sender_who_writes_lines_of_a_slip_gains_nothing(self):
        # A From or Message-ID that holds line ends and what looks like other parts.
        forged = asks.read_slip(raw_slip(dmarc='fail', sender=SENDER + f'\nid\nx@y.example\nend\ndmarc {"x" * 43}\npass'), KEY)
        self.assertFalse(asks.checked(forged, SENDER))
        self.assertIsNone(forged.sender)
        twice = asks.read_slip(raw_slip(ident=f'a@b.example\nend {KEY}'), KEY)
        self.assertIsNone(twice, 'even with the secret, one part more is no slip')

    def test_whose_address_counts_as_checked(self):
        def good(**values):
            return asks.checked(asks.read_slip(raw_slip(**values), KEY), values.get('sender', SENDER))
        self.assertTrue(good())
        self.assertTrue(good(dmarc='none', dkim=('supplier.example',)))
        for values in ({'dmarc': 'fail'}, {'dmarc': 'none'}, {'dmarc': ''}, {'dmarc': 'none', 'dkim': ('evil.example',)},
                       {'dmarc': 'none', 'dkim': ('example',)}, {'envelope': ''}, {'user': 'ravi@example.com'}):
            self.assertFalse(good(**values), values)
        self.assertFalse(asks.checked(asks.read_slip(raw_slip(), KEY), 'boss@supplier.example'), 'a slip of another sender')
        self.assertFalse(asks.checked(None, SENDER))

    def test_no_word_about_spam_counts_as_spam(self):
        for word, is_spam in (('0', False), ('false', False), ('1', True), ('true', True), ('', True), ('odd', True)):
            self.assertEqual(asks.spam(asks.read_slip(raw_slip(spam=word), KEY)), is_spam, word)

    def test_the_automatic_decision(self):
        good = dict(checked_sender=True, is_spam=False, automatic=False, ours=False, known=True, link_seen=False,
                    today=2, per_day=3)
        self.assertIsNone(asks.automatic_problem(**good))
        for change, code in (({'checked_sender': False}, 'not_checked'), ({'is_spam': True}, 'spam'),
                             ({'automatic': True}, 'automatic_mail'), ({'ours': True}, 'own_address'),
                             ({'known': False}, 'unknown_sender'), ({'link_seen': True}, 'link_seen'),
                             ({'today': 3}, 'day_limit'), ({'per_day': 0}, 'automatic_off'), ({'answer': True}, 'answer_to_us')):
            self.assertEqual(asks.automatic_problem(**{**good, **change}), code)
            self.assertIn(code, asks.REASONS)


class Files(unittest.TestCase):
    """`incoming.py`: what a stranger's file may be."""

    def check(self, content, name='plan.pdf'):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'x')
            Path(path).write_bytes(content)
            return incoming.check(path, incoming.clean_name(name))

    @staticmethod
    def zipped(*names, content=b'x'):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as archive:
            for name in names:
                archive.writestr(name, content)
        return out.getvalue()

    def test_names(self):
        for given, clean in (('a/b\\..\\plan.pdf', 'plan.pdf'), ('  x\r\n.pdf ', 'x.pdf'), ('photo\u202efdp.exe', 'photofdp.exe'),
                             ('', 'file'), ('...', 'file'), ('con.pdf', '_con.pdf'), ('a<b>:c.pdf', 'a-b--c.pdf')):
            self.assertEqual(incoming.clean_name(given), clean)
        long = incoming.clean_name('x' * 400 + '.pdf')
        self.assertTrue(len(long) <= incoming.NAME_MAX and long.endswith('.pdf'))

    def test_kinds(self):
        self.assertIsNone(self.check(b'%PDF').problem)
        for name in ('a.exe', 'a.pdf.js', 'a.docm', 'a.HTML', 'a.iso', 'a.lnk'):
            self.assertEqual(self.check(b'x', name).problem, 'refused_kind', name)
        self.assertEqual(self.check(b'MZ\x90', 'plan.pdf').problem, 'refused_kind', 'a program under another name')
        self.assertIsNone(self.check(self.zipped('a.pdf', 'b/c.xlsx'), 'a.zip').problem)
        self.assertEqual(self.check(self.zipped('a.pdf', 'run.exe'), 'a.zip').problem, 'refused_kind')
        self.assertEqual(self.check(self.zipped('word/vbaProject.bin'), 'a.docx').problem, 'refused_kind')
        self.assertEqual(self.check(self.zipped('inner.zip'), 'a.zip').problem, 'locked_archive')
        self.assertEqual(self.check(b'PK\x03\x04broken', 'a.zip').problem, 'locked_archive')

    def program(self, content, name='plan.pdf'):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'x')
            Path(path).write_bytes(content)
            return incoming.program(path, name)

    def test_programs_are_a_part_of_the_refused_kinds(self):
        self.assertLess(set(incoming.PROGRAM_KINDS), set(incoming.REFUSED_KINDS))
        self.assertFalse(set(incoming.PROGRAM_KINDS) & set('docm xlsm xla ppam rar 7z zip iso dmg html svg mdb bin website url'.split()))

    def test_what_is_a_program(self):
        zipped, exe = self.zipped, b'MZ\x90\0\3'
        locked = bytearray(zipped('a.pdf', 'setup.exe'))
        for at in (6, locked.index(b'PK\1\2') + 8, locked.rindex(b'PK\1\2') + 8):
            locked[at] |= 1         # the mark of a password
        msi = bytearray(self.office('WordDocument'))
        msi[1024 + 80:1024 + 96] = bytes.fromhex('84100c0000000000c000000000000046')
        deep = lambda n: zipped('a.zip', content=deep(n - 1)) if n else zipped('a.pdf', content=exe)  # noqa: E731
        for name, content, kind in (
                ('a.exe', b'x', 'exe'), ('a.pdf.BAT', b'x', 'bat'), ('a.exe. ', b'x', 'exe'), ('a.pdf', exe, 'content'), ('a.pdf', b'\x7fELF', 'content'),
                ('a.lnk', b'x', 'lnk'), ('a.doc', bytes(msi), 'msi'), ('a.doc', zipped('a.doc', content=bytes(msi)), 'msi'),
                ('a.url', b'[InternetShortcut]\r\nURL=file://10.0.0.1/x.exe', 'url'), ('a.zip', zipped('a.pdf', 'b/run.CMD'), 'cmd'),
                ('a.zip', zipped('x.rar', 'y.docm', 'z.exe'), 'exe'), ('a.zip', bytes(locked), 'exe'), ('a.zip', zipped('a.pdf', content=exe), 'content'),
                ('a.zip', zipped('a.zip', content=zipped('b.js')), 'js'), ('a.zip', deep(2), 'content'), ('a.dat', zipped('b.ps1'), 'ps1'),
                ('a.docx', zipped('word/document.xml', 'setup.exe'), 'exe'), ('a.odt', zipped('mimetype', 'Scripts/x.bat'), 'bat')):
            self.assertEqual(self.program(content, name), kind, (name, kind))
        for name, content in (
                ('a.pdf', b'%PDF-1.7'), ('a.txt', b'#!/bin/sh'), ('a.txt', b'MZ Motors, price list'), ('a.docm', b'x'), ('a.rar', b'Rar!\x1a\x07'),
                ('a.7z', b"7z\xbc\xaf'\x1c"), ('a.iso', b'x'), ('a.html', b'x'), ('a.svg', b'x'), ('a.bin', b'x'), ('a.mdb', b'x'), ('a.txt', b''),
                ('a.url', b'[InternetShortcut]\r\nURL=https://example.com/a.exe'), ('a.doc', self.office('WordDocument', 'Macros')),
                ('a.docx', zipped('[Content_Types].xml', 'word/vbaProject.bin', 'word/embeddings/oleObject1.bin')), ('a.zip', b'PK\3\4broken'),
                ('a.odt', zipped('mimetype', 'Scripts/python/sums.py')), ('a.zip', zipped('a.pdf', 'b.xlsm')), ('a.zip', deep(3))):
            self.assertIsNone(self.program(content, name), name)

    def test_names_that_only_look_like_a_program_s(self):
        for name in ('Site list www.example.com', 'bill from www.firm.pl', 'Notes 12.run', 'www.example.com'):
            self.assertIsNone(self.program(b'words', name), name)
            self.assertIsNone(self.program(self.zipped(name), 'a.zip'), name)
            self.assertEqual(self.program(b'MZ\x90\0', name), 'content', name)
        for name, kind in (('setup.com', 'com'), ('tool.pl', 'pl'), ('install.run', 'run'), ('my setup.exe', 'exe'), ('www.exe', 'exe')):
            self.assertEqual(self.program(b'words', name), kind, name)

    def test_every_name_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'x')
            Path(path).write_bytes(b'words')
            self.assertEqual(incoming.program(path, 'a.pdf', 'a.js'), 'js')
            self.assertIsNone(incoming.program(path, 'a.pdf', 'b.pdf'))
            self.assertEqual(incoming.program(path, *(f'{n}.pdf' for n in range(51))), 'names')

    def test_a_shortcut_to_a_program_however_it_is_written(self):
        to = lambda where: f'[InternetShortcut]\r\nURL={where}\r\n'  # noqa: E731
        for data in (to('file://x/a.exe').encode('utf-16'), to('file://x/a.exe').encode('utf-16-le'), b'\xef\xbb\xbfURL=file://x/a.exe',
                     b'; ' + b'x' * 9000 + b'\r\n' + to('file://x/a.exe').encode(), b'[InternetShortcut]\rURL=file://x/a.exe', b'x' * (1 << 20)):
            self.assertEqual(self.program(data, 'a.url'), 'url', data[:20])
            self.assertEqual(self.program(self.zipped('a.url', content=data), 'a.zip'), 'url', data[:20])
        for data in (to('https://example.com/').encode('utf-16'), b'; ' + b'x' * 9000 + b'\r\n' + to('https://example.com/').encode()):
            self.assertIsNone(self.program(data, 'a.url'))

    def test_a_zip_with_much_after_its_end(self):
        for more in (b'x' * 70000, b'PK\5\6' * 20 + b'x' * 70000):
            self.assertEqual(self.program(self.zipped('a.pdf', 'setup.exe') + more, 'a.zip'), 'exe')
            self.assertIsNone(self.program(self.zipped('a.pdf') + more, 'a.zip'))

    def test_a_program_in_a_zip_that_says_less_than_it_holds(self):
        lying = self.deflated(a=b'MZ\x90\0' + bytes(500)).replace((504).to_bytes(4, 'little'), (3).to_bytes(4, 'little'))
        self.assertIsNone(self.program(lying, 'a.zip'), 'nobody can unpack it either')
        self.assertEqual(self.check(lying, 'a.zip').problem, 'locked_archive', 'and it is no file we keep')

    def test_the_scanner_s_word_is_needed(self):
        found = self.check(b'a VIRUS here')
        self.assertEqual((found.problem, found.detail), ('infected', 'Test-Virus'))
        with mock.patch.object(scanner, 'silent', True):
            self.assertEqual(self.check(b'x').problem, 'not_scanned')
        with mock.patch.object(incoming, 'SCANNER_PORT', 1):
            self.assertEqual(self.check(b'x').problem, 'not_scanned')
        self.assertEqual(incoming.read_answer(b"Can't allocate memory ERROR\0")[0], 'not_scanned')
        self.assertEqual(incoming.read_answer(b'INSTREAM size limit exceeded. ERROR\0')[0], 'locked_archive',
                         'an answer: trying again would never end')

    # The older Office files: a container of sectors with a directory of named streams.

    @staticmethod
    def office(*names, stream=None):
        """A small OLE file: header, one table sector, the directory, then `stream` (its name is the first one)."""
        import struct
        size = 512
        data = (stream or b'').ljust(max(4096, -(-len(stream or b'') // size) * size), b'\0')
        sectors = len(data) // size
        folders = -(-(len(names) + 1) // 4)
        table = [0xFFFFFFFD] + [n + 2 if n + 1 < folders else 0xFFFFFFFE for n in range(folders)]
        table += [len(table) + n + 1 if n + 1 < sectors else 0xFFFFFFFE for n in range(sectors)]
        header = bytes.fromhex('d0cf11e0a1b11ae1') + bytes(16) + struct.pack('<HHHHH', 0x3E, 3, 0xFFFE, 9, 6) + bytes(6)
        header += struct.pack('<IIIIIIIII', 0, 1, 1, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0) + struct.pack('<I', 0)
        header += b'\xff' * (512 - len(header))

        def entry(name, kind, start, length):
            coded = (name + '\0').encode('utf-16-le')
            return (coded.ljust(64, b'\0') + struct.pack('<HBB', len(coded), kind, 1) + b'\xff' * 12 + bytes(36)
                    + struct.pack('<IQ', start, length))
        folder = entry('Root Entry', 5, 0xFFFFFFFE, 0) + b''.join(
            entry(name, 2 if not at else 1, 1 + folders if not at else 0, len(data) if not at else 0)
            for at, name in enumerate(names))
        return header + struct.pack('<128I', *(table + [0xFFFFFFFF] * (128 - len(table)))) \
            + folder.ljust(folders * 512, b'\0') + data

    def test_an_older_office_file_with_macros(self):
        import struct
        for names in (('WordDocument', 'Macros'), ('Workbook', '_VBA_PROJECT_CUR'), ('WordDocument', 'vba'),
                      ('WordDocument', 'x', 'y', 'z', 'q', '_VBA_PROJECT')):
            self.assertEqual(self.check(self.office(*names), 'a.doc').problem, 'refused_kind', names)
        for names in (('WordDocument', 'ObjectPool'), ('Workbook', 'Macros of mine')):
            self.assertIsNone(self.check(self.office(*names), 'a.doc').problem, names)
        macro = struct.pack('<HHIHHIIII', 0x1F, 0x3FF, 20, 2, 0x400, 12, 7, 1, 2)
        plain = struct.pack('<HHIHHIIII', 0x1F, 0x3FF, 20, 2, 0x400, 12, 0, 0, 2)
        for at in (0, 500, 3000):        # 500: across two sectors
            deck = lambda record: self.office('PowerPoint Document', stream=b'x' * at + record)  # noqa: E731
            self.assertEqual(self.check(deck(macro), 'a.ppt').problem, 'refused_kind', at)
            self.assertIsNone(self.check(deck(plain), 'a.ppt').problem, at)
        sheet = lambda kind: struct.pack('<HHIBB', 0x809, 6, 0, 0, 0) + struct.pack('<HHIBB', 0x85, 6, 0, 0, kind)  # noqa: E731
        self.assertEqual(self.check(self.office('Workbook', stream=sheet(1)), 'a.xls').problem, 'refused_kind', 'an old macro sheet')
        self.assertIsNone(self.check(self.office('Workbook', stream=sheet(0)), 'a.xls').problem)
        self.assertEqual(self.check(self.office('EncryptedPackage'), 'a.xlsx').problem, 'locked_archive')
        self.assertEqual(self.check(self.office('WordDocument')[:700], 'a.doc').problem, 'locked_archive', 'damaged')
        self.assertEqual(self.check(self.zipped('a.doc', content=self.office('WordDocument', 'Macros')), 'a.zip').problem,
                         'refused_kind', 'inside a zip')

    def test_more_kinds_that_run_or_fetch_something(self):
        for end in 'rdp iqy slk mdb accdb appinstaller diagcab pyc xht svgz sct'.split():
            self.assertEqual(self.check(b'x', 'a.' + end).problem, 'refused_kind', end)

    def test_what_the_scanner_would_skip_is_refused(self):
        with mock.patch.multiple(incoming, ENTRY_MAX=1000, UNPACKED_MAX=2500):
            self.assertIsNone(self.check(self.deflated(a=b'x' * 1000, b=b'x' * 1000), 'a.zip').problem)
            for files in ({'a': b'x' * 1001}, {n: b'x' * 900 for n in 'abc'}):
                self.assertEqual(self.check(self.deflated(**files), 'a.zip').problem, 'locked_archive', len(files))
            # A zip that says less than it holds.
            for wrong in (999, 0):
                lying = self.deflated(a=b'x' * 5000).replace((5000).to_bytes(4, 'little'), wrong.to_bytes(4, 'little'))
                self.assertEqual(self.check(lying, 'a.zip').problem, 'locked_archive', wrong)
            # One office file in a zip counts with what it holds itself.
            inner = self.deflated(a=b'x' * 900, b=b'x' * 900, c=b'x' * 900)
            self.assertEqual(self.check(self.deflated(**{'a.docx': inner}), 'a.zip').problem, 'locked_archive')

    @staticmethod
    def deflated(**files):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return out.getvalue()

    def test_a_program_under_another_name_in_a_zip(self):
        self.assertEqual(self.check(self.zipped('a.pdf', content=b'MZ\x90'), 'a.zip').problem, 'refused_kind')

    def test_the_scanner_s_word_that_a_file_is_over_its_limits_is_no_virus(self):
        said = incoming.read_answer(b'stream: Heuristics.Limits.Exceeded.MaxFileSize FOUND\0')
        self.assertEqual(said[0], 'locked_archive')

    def test_a_zip_of_very_many_names_is_refused_before_its_list_is_read(self):
        four = self.zipped(*'abcd')
        with mock.patch.object(incoming, 'ZIP_NAMES_MAX', 3), \
                mock.patch.object(zipfile, 'ZipFile', side_effect=AssertionError('the list was read')):
            self.assertEqual(self.check(four, 'a.zip')[:2], ('locked_archive', 'too many files'))
        # Python does not believe the count, so a count that says less must not help.
        few = self.zipped(*(str(n) for n in range(200)))
        few = few.replace((200).to_bytes(2, 'little') * 2, (1).to_bytes(2, 'little') * 2)
        with mock.patch.multiple(incoming, ZIP_NAMES_MAX=100, ZIP_LIST_MAX=4000), \
                mock.patch.object(zipfile, 'ZipFile', side_effect=AssertionError('the list was read')):
            self.assertEqual(self.check(few, 'a.zip').problem, 'locked_archive')


# ---------- a mail arrives ----------

class Arrives(Case):
    def test_a_known_sender_is_asked_once_and_alone(self):
        know()
        row, done = arrive(people=OURS)
        self.assertTrue(done)
        self.assertEqual((row['state'], row['automatic'], row['reason']), ('Asked', 1, ''))
        self.assertEqual(len(MAILS), 1)
        mail = MAILS[0]
        self.assertEqual(mail['recipients'], [SENDER])
        self.assertEqual(mail['auto_submitted'], 'auto-replied')
        self.assertEqual(mail['subject'], 'Re: Plan')
        self.assertEqual(mail['headers'], {'In-Reply-To': '<first@supplier.example>',
                                           'References': '<first@supplier.example>'})
        self.assertRegex(mail['message_id'], r'^file-request\.[0-9a-f]{32}@erp\.example\.com$')
        self.assertEqual(mail['reply_to'], OURS[0], "Frappe's account settings do not change it")
        text = re.sub(r'<[^>]+>', '|', mail['message'])
        self.assertRegex(text, r'^\|Hello,\|\|This is an automated email\. Ravi may not be able to download the file from '
                               r'the link you sent\.\|\|Please upload the file here instead: \|https://erp\.example\.com/'
                               r'file-request#[A-Za-z0-9_-]{43}\|\|\|The link works until 9 December\.\|$')
        self.assertNotIn('blind', json.dumps(mail))
        for _ in range(2):
            arrive(people=OURS)
        self.assertEqual(len(MAILS), 1, 'the same mail again asks nothing')

    def test_the_outside_link_and_the_secret_are_kept_nowhere(self):
        know()
        arrive()
        kept = json.dumps(base.TABLES[asks.DOCTYPE], default=str) + json.dumps(base.TABLES[asks.EVENT], default=str)
        self.assertNotIn('we.tl', kept)
        self.assertNotIn(token(), kept)
        self.assertNotIn(SENDER, json.dumps(base.TABLES[asks.WRITTEN], default=str))

    def test_who_is_not_asked_by_itself(self):
        know()
        for change, reason in (
                ({'slip': {'dmarc': 'fail'}}, 'not_checked'), ({'slip': {'spam': '1'}}, 'spam'), ({'slip': {'spam': ''}}, 'spam'),
                ({'List_Id': '<n.example>'}, 'automatic_mail'), ({'Auto_Submitted': 'auto-replied'}, 'automatic_mail'),
                ({'sender': STRANGER}, 'unknown_sender'), ({'sender': 'boss@example.com'}, 'own_address'),
                ({'slip': {'envelope': ''}}, 'not_checked')):
            with self.subTest(change):
                row, _ = arrive(ident=f'm{len(base.TABLES[asks.DOCTYPE])}@x.example',
                                text=f'https://we.tl/{len(base.TABLES[asks.DOCTYPE])}', **change)
                self.assertEqual((row['state'], row['reason']), ('Noticed', reason))
        self.assertEqual(MAILS, [])

    def test_a_header_the_sender_added_is_not_believed(self):
        know()
        row, _ = arrive(slip={'dmarc': 'fail'}, Authentication_Results='mx.example.com; dmarc=pass; dkim=pass',
                        X_Spam_Result='ham')
        self.assertEqual((row['checked'], row['reason']), (0, 'not_checked'))

    def test_known_means_that_one_of_these_recipients_wrote_to_this_address(self):
        know('other@example.com')
        self.assertEqual(arrive()[0]['reason'], 'unknown_sender')
        slip = asks.read_slip(raw_slip(sender=OURS[1], to=(SENDER, OURS[0]), user=OURS[1], dmarc=''), KEY)
        file_requests.written(slip)
        self.assertEqual(len(base.TABLES[asks.WRITTEN]), 2, 'colleagues are not noted')
        row, _ = arrive(people=OURS[:2], ident='b@x.example', text='https://we.tl/2')
        self.assertEqual(row['state'], 'Asked')
        file_requests.written(asks.read_slip(raw_slip(sender=SENDER, to=(STRANGER,), user=''), KEY))
        self.assertEqual(len(base.TABLES[asks.WRITTEN]), 2, 'an outsider\'s mail makes nobody known')

    def test_three_a_day_then_only_by_a_click(self):
        know()
        states = [arrive(ident=f'{n}@x.example', text=f'https://we.tl/{n}')[0]['state'] for n in range(5)]
        self.assertEqual(states, ['Asked'] * 3 + ['Noticed'] * 2)
        self.assertEqual(file_requests.ask('4@x.example'), {'state': 'asked'}, 'a known sender: no question first')
        base.NOW[0] += timedelta(days=1)
        self.assertEqual(arrive(ident='next@x.example', text='https://we.tl/next')[0]['state'], 'Asked')

    def test_the_number_a_day_is_a_setting(self):
        know()
        base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]['file_request_auto_per_day'] = 0
        self.assertEqual(arrive()[0]['reason'], 'automatic_off')

    def test_a_site_that_had_the_page_before_the_update_starts_with_the_default(self):
        stored = base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]
        stored.pop('file_request_auto_per_day', None)
        # What Frappe reads there: 0.
        with mock.patch.object(fake.db, 'get_single_value', lambda doctype, key: stored.get(key, 0)):
            self.assertEqual(service.settings()['file_request_auto_per_day'], 3)
            stored['file_request_auto_per_day'] = 0
            self.assertEqual(service.settings()['file_request_auto_per_day'], 0)

    def test_two_machines_do_not_go_on_answering_each_other(self):
        know()
        first, _ = arrive()
        ours = MAILS[0]['message_id']
        again, _ = arrive(ident='auto1@x.example', text='Ticket 7 opened. https://we.tl/other', References=f'<{ours}>')
        self.assertEqual(again['reason'], 'answer_to_us')
        quoted, _ = arrive(ident='auto2@x.example', text=f'> {LINK}')
        self.assertEqual(quoted['reason'], 'old_text')
        self.assertEqual(arrive(ident='auto3@x.example', text=LINK)[0]['reason'], 'link_seen')
        self.assertEqual(len(MAILS), 1)

    def test_a_link_only_in_the_signature_is_asked_for_by_a_click(self):
        know()
        row, _ = arrive(text=f'See you at ten.\nBest regards,\nVendor\nOur brochure: {LINK}')
        self.assertEqual((row['reason'], len(MAILS)), ('old_text', 0))
        fake.session.user = OURS[0]
        self.assertEqual(file_requests.ask(row['mail_id'], link='https://supplier.example/')['state'], 'not_a_file_link')
        self.assertEqual(file_requests.ask(row['mail_id'], link=LINK)['state'], 'asked')
        self.assertEqual(len(MAILS), 1)

    def test_a_second_delivery_adds_its_recipients(self):
        know()
        arrive(people=OURS[:1])
        row, _ = arrive(people=OURS[1:2])
        self.assertEqual(row['recipients'].split(), list(OURS[:2]))
        row, _ = arrive(people=OURS[2:], slip={'dmarc': 'fail', 'to': OURS[2:]})
        self.assertEqual(len(row['recipients'].split()), 2, 'a forged copy adds nobody')

    def test_mails_without_a_file_link_and_mails_to_others_are_nothing(self):
        for more in ({'text': 'https://example.org/x'}, {'slip': {'to': ('x@elsewhere.example',)}}):
            self.assertEqual(arrive(**more), (None, True))

    def test_the_pairs_of_earlier_mails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'pairs')
            Path(path).write_text(f'{OURS[0]}\t{SENDER}\n{OURS[0]}\t{OURS[1]}\nx@y.example\tz@y.example\nbroken\n')
            self.assertEqual(file_requests.import_written(path), 1)
        self.assertEqual(arrive()[0]['state'], 'Asked')


# ---------- the person ----------

class Person(Case):
    def test_an_unknown_sender_takes_one_yes_for_everybody(self):
        arrive(people=OURS)
        ident = 'first@supplier.example'
        self.assertEqual(file_requests.state(ident), {'state': 'not_asked'})
        self.assertEqual(file_requests.ask(f'<{ident}>'), {'state': 'confirm'})
        self.assertEqual(MAILS, [])
        base.as_user(OURS[1])
        self.assertEqual(file_requests.ask(ident, confirmed='1'), {'state': 'asked'})
        self.assertIn('Priya may not be able', MAILS[0]['message'])
        self.assertNotIn('automated', MAILS[0]['message'])
        self.assertEqual((MAILS[0]['reply_to'], MAILS[0]['auto_submitted']), (OURS[1], 'auto-replied'))
        base.as_user(OURS[0])
        self.assertEqual(file_requests.ask(ident, confirmed=1), {'state': 'asked_before'})
        self.assertEqual(file_requests.state(ident), {'state': 'asked'})
        self.assertEqual(len(MAILS), 1)

    def test_a_known_name_with_a_forged_address_or_spam_is_asked_about(self):
        know()
        for n, slip in enumerate(({'dmarc': 'fail'}, {'spam': '1'})):
            arrive(ident=f'{n}@x.example', text=f'https://we.tl/{n}', slip=slip)
            self.assertEqual(file_requests.ask(f'{n}@x.example'), {'state': 'confirm'})

    def test_lists_and_unknown_mails_are_no_file_links(self):
        arrive(ident='list@x.example', List_Id='<n.example>')
        for ident in ('list@x.example', 'never@seen.example', '', None, 'x', {'a': 1}):
            self.assertEqual(file_requests.ask(ident, confirmed=1), {'state': 'not_a_file_link'})
            self.assertEqual(file_requests.state(ident), {'state': 'not_a_file_link'})
        self.assertEqual(MAILS, [])

    def test_only_colleagues(self):
        arrive()
        for name in ('Guest', CUSTOMER):
            base.as_user(name)
            for call in (file_requests.state, file_requests.ask):
                with self.assertRaises(Exception):
                    call('first@supplier.example')
        base.TABLES['Employee']['E1'] = {'name': 'E1', 'user_id': CUSTOMER, 'status': 'Active'}
        base.TABLES['User'][CUSTOMER]['email'] = OURS[0]
        self.assertEqual(file_requests.state('first@supplier.example'), {'state': 'not_asked'}, 'an employee without the desk')

    def test_only_somebody_who_got_the_mail_may_ask(self):
        arrive(people=OURS[:1])
        user('other@example.com')
        base.as_user('other@example.com')
        self.assertEqual(file_requests.state('first@supplier.example'), {'state': 'not_a_file_link'})
        self.assertEqual(file_requests.ask('first@supplier.example', confirmed=1), {'state': 'not_a_file_link'})
        self.assertEqual(MAILS, [])
        # Who reads a shared address is known to the mail server only; there the mail itself is the proof.
        arrive(people=('office@example.com',), ident='shared@x.example', text='https://we.tl/shared')
        self.assertEqual(file_requests.ask('shared@x.example', confirmed=1), {'state': 'asked'})

    def test_a_person_s_clicks_have_a_limit(self):
        with mock.patch.object(asks, 'ASKS_PER_PERSON_DAY', 1):
            for n in range(2):
                arrive(ident=f'{n}@x.example', text=f'https://we.tl/{n}')
            file_requests.ask('0@x.example', 1)
            with self.assertRaises(Exception):
                file_requests.ask('1@x.example', 1)
        self.assertEqual(len(MAILS), 1)


# ---------- the sender ----------

class Sender(Case):
    def setUp(self):
        super().setUp()
        know()
        self.row, _ = arrive(people=OURS, cc=(CUSTOMER,))
        self.secret = token()
        base.as_user('Guest')

    def test_the_whole_way(self):
        self.assertEqual(upload(self.secret), {'ok': True})
        told = MAILS[-3:]
        self.assertEqual([m['recipients'] for m in told], [[p] for p in OURS], 'each of ours alone, nobody else')
        for mail in told:
            text = re.sub(r'<[^>]+>', '|', mail['message'])
            self.assertRegex(text, r'^\|The file you were sent is ready: Plan\.pdf\|\|Download it here: \|'
                                   r'https://erp\.example\.com/received-file\?id=[A-Za-z0-9_-]{43}\|\|$')
            self.assertEqual(mail['headers']['In-Reply-To'], '<first@supplier.example>')
            self.assertNotIn('attachments', mail)
        self.assertEqual(sum(m['recipients'] == [SENDER] for m in MAILS), 2, 'the request and the code, no receipt')
        self.assertEqual(kinds(self.row['name']), ['Mail noticed', 'Request sent', 'Link opened', 'Code sent', 'Code right',
                                                   'Uploaded', 'Kept', 'Told'])
        self.assertEqual(request_public.open_link(self.secret)['code'], 'link_used')
        base.as_user(OURS[0])
        self.assertEqual(file_requests.state('first@supplier.example'), {'state': 'received'})

    def test_the_code_goes_to_the_sender_only_and_counts_for_its_request(self):
        self.assertEqual(request_public.open_link(self.secret), {'ok': True})
        self.assertEqual((MAILS[-1]['recipients'], MAILS[-1]['now']), ([SENDER], True))
        code = the_code()
        self.assertNotIn(code, json.dumps(base.TABLES[asks.DOCTYPE], default=str))
        know(outside='two@supplier.example')
        arrive(ident='2@x.example', text='https://we.tl/2', sender='two@supplier.example')
        other = token()
        request_public.open_link(other)
        if the_code() != code:
            self.assertEqual(request_public.confirm(other, code)['code'], 'wrong_code')
        self.assertTrue(request_public.confirm(self.secret, code)['ok'])
        self.assertEqual(request_public.confirm(self.secret, code)['code'], 'code_needed', 'a code works once')

    def test_nothing_about_people_before_the_code(self):
        for answer in (request_public.open_link(self.secret), request_public.open_link('x' * 43), request_public.open_link(None),
                       request_public.confirm('x' * 43, '123456'), request_public.confirm(self.secret, '')):
            self.assertLessEqual(set(answer), {'ok', 'code'}, answer)

    def test_wrong_codes_lock_the_request(self):
        request_public.open_link(self.secret)
        wrong = f'{(int(the_code()) + 1) % 1000000:06d}'
        codes = [request_public.confirm(self.secret, wrong)['code'] for _ in range(5)]
        self.assertEqual(codes, ['wrong_code'] * 4 + ['link_locked'])
        self.assertEqual(request_public.open_link(self.secret)['code'], 'link_locked')
        self.assertFalse(request_public.confirm(self.secret, the_code())['ok'])

    def test_a_new_code_does_not_give_new_tries(self):
        request_public.open_link(self.secret)
        wrong = f'{(int(the_code()) + 1) % 1000000:06d}'
        for _ in range(4):
            request_public.confirm(self.secret, wrong)
        base.NOW[0] += timedelta(minutes=2)
        request_public.open_link(self.secret)
        wrong = f'{(int(the_code()) + 1) % 1000000:06d}'
        self.assertEqual(request_public.confirm(self.secret, wrong)['code'], 'link_locked')

    def test_codes_are_not_a_mail_cannon(self):
        for _ in range(12):
            request_public.open_link(self.secret)
        self.assertEqual(sum('code is' in m['message'] for m in MAILS), 1, 'one within a minute')
        for _ in range(9):
            base.NOW[0] += timedelta(minutes=2)
            request_public.open_link(self.secret)
        self.assertLessEqual(sum('code is' in m['message'] for m in MAILS), 5, 'codes_per_link_hour')

    def test_a_code_and_a_link_end(self):
        request_public.open_link(self.secret)
        code = the_code()
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(request_public.confirm(self.secret, code)['code'], 'code_expired')
        base.NOW[0] += timedelta(days=7)
        self.assertEqual(request_public.open_link(self.secret), {'ok': False, 'code': 'link_ended', 'person': 'Ravi'})
        file_requests.sweep()
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Ended')

    def zone(self, hours):
        """The site's clock after another zone in System Settings; the real time is the same."""
        moved = mock.patch.object(file_requests, 'now_datetime', lambda: base.NOW[0] + timedelta(hours=hours))
        moved.start()
        self.addCleanup(moved.stop)

    def test_a_new_time_zone_makes_no_code_ticket_or_link_live_longer(self):
        request_public.open_link(self.secret)
        self.zone(-18)
        base.NOW[0] += timedelta(minutes=11)
        self.assertEqual(request_public.confirm(self.secret, the_code())['code'], 'code_expired')
        request_public.open_link(self.secret)
        ticket = request_public.confirm(self.secret, the_code())['ticket']
        self.zone(-23)
        base.NOW[0] += timedelta(minutes=asks.UPLOAD_MINUTES + 1)
        self.assertEqual(file_requests.finish(self.secret, ticket, 'a.pdf', 1)['code'], 'ticket_ended')
        base.NOW[0] += timedelta(days=7)
        self.assertEqual(request_public.open_link(self.secret)['code'], 'link_ended')
        file_requests.sweep()
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Ended')

    def test_and_ends_none_sooner(self):
        request_public.open_link(self.secret)
        self.zone(26)
        ticket = request_public.confirm(self.secret, the_code())['ticket']
        self.zone(52)
        self.assertEqual(file_requests.part(self.secret, ticket, '0', b'x')['have'], 1)
        base.NOW[0] += timedelta(days=6, hours=20)
        self.zone(26)
        file_requests.sweep()
        self.assertEqual(request_public.open_link(self.secret), {'ok': True})

    def test_requests_open_at_the_update(self):
        """The link keeps its end; an open code and an open upload end, and the sender gets a new code."""
        from erpnext_drive_integrations.file_links.patches import real_times
        request_public.open_link(self.secret)
        row = base.TABLES[asks.DOCTYPE][self.row['name']]
        ends, row['ends_utc'] = row['ends_utc'], None
        with mock.patch.object(real_times, 'now_datetime', lambda: base.NOW[0]), mock.patch.object(
                real_times.frappe, 'get_all', lambda *a, **k: [dict(row)] if row['ends_utc'] is None else []), mock.patch.object(
                real_times.frappe.db, 'set_value', lambda doctype, name, values, **k: row.update(values)):
            real_times.execute()
            real_times.execute()
        self.assertEqual((row['ends_utc'], row['code_digest'], row['ticket_digest']), (ends, None, None))
        self.assertEqual(request_public.confirm(self.secret, '123456')['code'], 'code_needed')
        self.assertEqual(request_public.open_link(self.secret), {'ok': True})

    def test_an_upload_needs_its_own_ticket(self):
        self.assertEqual(file_requests.part(self.secret, None, '0', b'x')['code'], 'ticket_ended')
        request_public.open_link(self.secret)
        ticket = request_public.confirm(self.secret, the_code())['ticket']
        self.assertEqual(file_requests.part(self.secret, 'x' * 43, '0', b'x')['code'], 'ticket_ended')
        self.assertEqual(file_requests.part('x' * 43, ticket, '0', b'x')['code'], 'link_not_found')
        base.NOW[0] += timedelta(minutes=asks.UPLOAD_MINUTES + 1)
        self.assertEqual(file_requests.finish(self.secret, ticket, 'a.pdf', 1)['code'], 'ticket_ended')

    def test_parts_follow_each_other_and_stop_at_the_limit(self):
        base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]['file_request_max_mb'] = 1
        request_public.open_link(self.secret)
        ticket = request_public.confirm(self.secret, the_code())['ticket']
        send = lambda at, content: file_requests.part(self.secret, ticket, at, content)  # noqa: E731
        self.assertEqual(send('5', b'x'), {'ok': False, 'code': 'wrong_part', 'have': 0})
        self.assertEqual(send('0', b'abcdef')['have'], 6)
        self.assertEqual(send('2', b'CD')['have'], 4, 'a repeated piece starts again from there')
        self.assertEqual(send('4', b'x' * 1048576)['code'], 'file_too_large')
        self.assertEqual(send('0', b'x' * (asks.PART_BYTES + 1))['code'], 'wrong_part')
        self.assertEqual(file_requests.finish(self.secret, ticket, 'a.pdf', '9')['code'], 'file_incomplete')

    def test_a_refused_file_is_gone_and_another_may_follow(self):
        self.assertEqual(upload(self.secret, b'MZ program', 'plan.pdf')['code'], 'refused_kind')
        self.assertEqual(base.TABLES[asks.KEPT], {})
        self.assertFalse(any('ready' in m['message'] or 'virus' in m['message'] for m in MAILS))
        self.assertEqual(os.listdir(os.path.join(site, 'private', 'file_requests')), [])

    def test_a_virus_is_never_kept_and_our_people_are_told_once(self):
        self.assertEqual(upload(self.secret, b'VIRUS one'), {'ok': False, 'code': 'refused_kind'}, 'not named to the sender')
        told = [m for m in MAILS if 'virus' in m['message']]
        self.assertEqual([m['recipients'] for m in told], [[p] for p in OURS])
        self.assertIn('The sender uploaded Plan.pdf, but it had a virus. We did not keep it.', told[0]['message'])
        self.assertEqual((base.TABLES[asks.KEPT], os.listdir(os.path.join(site, 'private', 'file_requests'))), ({}, []))
        ticket = request_public.open_link(self.secret) and None
        base.NOW[0] += timedelta(minutes=2)
        self.assertFalse(upload(self.secret, b'VIRUS two')['ok'], ticket)
        self.assertEqual(sum('virus' in m['message'] for m in MAILS), 3)

    def test_while_the_scanner_is_away_the_file_waits_and_nobody_can_open_it(self):
        scanner.silent = True
        self.assertEqual(upload(self.secret), {'ok': True})
        file_requests.scan_waiting()
        self.assertEqual((base.TABLES[asks.KEPT], sum('ready' in m['message'] for m in MAILS)), ({}, 0))
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual((len(base.TABLES[asks.KEPT]), sum('ready' in m['message'] for m in MAILS)), (1, 3))
        file_requests.scan_waiting()
        self.assertEqual(len(MAILS), 5)

    def test_a_file_waits_for_the_scanner_as_long_as_it_takes(self):
        scanner.silent = True
        upload(self.secret)
        for _ in range(9):
            base.NOW[0] += timedelta(days=5)
            file_requests.scan_waiting()
            file_requests.sweep()
        self.assertEqual((len(stored()), base.TABLES[asks.KEPT]), (1, {}))
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual([k['file_name'] for k in base.TABLES[asks.KEPT].values()], ['Plan.pdf'])

    CHECKING = 'We are still checking it for viruses.'

    def test_our_people_hear_once_after_an_hour_that_it_is_still_checked(self):
        scanner.silent = True
        upload(self.secret)
        base.NOW[0] += timedelta(minutes=59)
        file_requests.scan_waiting()
        self.assertEqual(sum(self.CHECKING in m['message'] for m in MAILS), 0)
        for _ in range(3):
            base.NOW[0] += timedelta(minutes=2)
            file_requests.scan_waiting()
        told = [m for m in MAILS if self.CHECKING in m['message']]
        self.assertEqual([m['recipients'] for m in told], [[p] for p in OURS])
        self.assertEqual(told[0]['message'], '<p>The sender uploaded Plan.pdf. We are still checking it for viruses. '
                                             'You will get it when the check is done.</p>')
        self.assertEqual(told[0]['headers']['In-Reply-To'], '<first@supplier.example>')
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual(sum('ready' in m['message'] for m in MAILS), 3)

    def test_the_hour_is_real_time(self):
        scanner.silent = True
        upload(self.secret)
        self.zone(26)
        file_requests.scan_waiting()
        self.assertEqual(sum(self.CHECKING in m['message'] for m in MAILS), 0)

    def test_the_code_s_mail(self):
        request_public.open_link(self.secret)
        self.assertEqual(MAILS[-1]['message'], f'<p>Your code is {the_code()}. It works for 10 minutes. Do not give it to anyone.</p>')

    def test_a_dead_scanner_is_asked_once_a_minute_and_not_once_for_each_file(self):
        scanner.silent = True
        upload(self.secret)
        scanner.pings = scanner.scans = 0
        file_requests.scan_waiting()
        self.assertEqual((scanner.pings, scanner.scans), (1, 0))

    def test_administrators_get_one_alert_after_an_hour_that_ends_by_itself(self):
        _, told = self.alerts()
        scanner.silent = True
        upload(self.secret)
        file_requests.scan_waiting()
        self.assertEqual(told, [])
        for _ in range(3):
            base.NOW[0] += timedelta(minutes=61)
            file_requests.scan_waiting()
        self.assertEqual(told, [('file-requests-scanner', 'open')])
        scanner.silent = False
        file_requests.scan_waiting()
        file_requests.scan_waiting()
        self.assertEqual(told, [('file-requests-scanner', 'open'), ('file-requests-scanner', 'resolved')])

    def test_an_open_alert_is_written_again_only_when_its_list_changed(self):
        rows, told = self.alerts()
        for text in ('one', 'one', 'one, two', 'one, two'):
            intake.tell_admins('x', True, 'A mail is missing', 'critical', text)
        self.assertEqual((len(told), [r['detail'] for r in rows.values()]), (2, ['one, two']))
        for text in ('one', 'other'):
            intake.tell_admins('x', False, 'A mail is missing', 'critical', text)
        self.assertEqual(told[2:], [('x', 'resolved')])

    def test_the_alert_says_unreachable_only_when_it_is(self):
        _, told = self.alerts()
        scanner.silent = True
        upload(self.secret)
        self.late()
        scanner.silent = False          # it answers, and fails on the file
        base.LOGGED.clear()
        with mock.patch.object(incoming, 'scan', lambda path: (incoming.NOT_SCANNED, "Can't allocate memory ERROR")):
            file_requests.scan_waiting()
        self.assertEqual(told, [('file-requests-scanner', 'open'), ('file-requests-scanner', 'resolved')])
        self.assertIn('answers but did not check', str(base.LOGGED))

    def test_the_words_of_the_alerts(self):
        with mock.patch.object(intake, 'tell_admins') as tell:
            file_requests.scan_waiting()
        self.assertEqual([(c.args[0], c.args[2]) for c in tell.call_args_list], [
            ('file-requests-scanner', 'Files from senders are waiting for the virus check. The virus scanner cannot be reached.'),
            ('file-requests-waiting-full', 'There is no more room for files waiting for the virus check. New ones are not accepted.')])

    def test_not_a_second_alert_beside_the_monitor_s_own(self):
        rows, told = self.alerts()
        rows['m'] = {'name': 'm', 'alert_key': 'host:virus-scanner', 'status': 'Open'}
        scanner.silent = True
        upload(self.secret)
        base.NOW[0] += timedelta(minutes=61)
        file_requests.scan_waiting()
        self.assertEqual(told, [])
        rows['m']['status'] = 'Resolved'        # the scanner runs, and the ERP still cannot reach it
        file_requests.scan_waiting()
        self.assertEqual(told, [('file-requests-scanner', 'open')])

    def test_waiting_files_never_fill_the_disk(self):
        _, told = self.alerts()
        scanner.silent = True
        with mock.patch.object(file_requests, '_waiting_max', lambda: 20), mock.patch.object(file_requests, '_max_mb', lambda: 10 / file_requests.MB):
            self.assertEqual(upload(self.secret, b'%PDF 78901')['ok'], True)
            know(outside='two@supplier.example')
            arrive(people=OURS[:1], sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
            base.as_user('Guest')
            second = token()
            file_requests.scan_waiting()
            self.assertEqual(told, [], 'there is room for one more')
            request_public.open_link(second)
            ticket = request_public.confirm(second, the_code())['ticket']
            self.assertTrue(file_requests.part(second, ticket, '0', b'%PDF 78901')['ok'])
            with mock.patch.object(file_requests, '_waiting_max', lambda: 15):
                file_requests.scan_waiting()
                self.assertEqual(told, [('file-requests-waiting-full', 'open')])
                self.assertEqual(file_requests.finish(second, ticket, 'a.pdf', 10), {'ok': False, 'code': 'waiting_full'})
                self.assertEqual(len(stored()), 1, 'the second is not kept')
            self.assertEqual([r['state'] for r in base.TABLES[asks.DOCTYPE].values()], ['Received', 'Asked'], 'the sender may try again')
            with mock.patch.object(file_requests, '_waiting_max', lambda: 10):
                self.assertEqual(file_requests.part(second, ticket, '0', b'x')['code'], 'waiting_full', 'before the bytes are sent')
            scanner.silent = False
            file_requests.scan_waiting()
        self.assertEqual(told[-1], ('file-requests-waiting-full', 'resolved'))

    # ---- "I will not send it"

    def ticket(self):
        request_public.open_link(self.secret)
        return request_public.confirm(self.secret, the_code())['ticket']

    def test_the_sender_says_no(self):
        ticket = self.ticket()
        file_requests.part(self.secret, ticket, '0', b'half')
        before = len(MAILS)
        self.assertEqual(request_public.decline(self.secret, ticket), {'ok': True, 'person': 'Ravi'})
        row = base.TABLES[asks.DOCTYPE][self.row['name']]
        self.assertEqual((row['state'], row['ticket_digest'], row['remind_utc'], stored()), ('Declined', None, None, []))
        self.assertEqual((kinds()[-1], len(MAILS)), ('Declined', before), 'no mail')
        over = {'ok': False, 'code': 'link_declined', 'person': 'Ravi'}
        self.assertEqual(request_public.open_link(self.secret), over)
        self.assertEqual(request_public.decline(self.secret, ticket), over)
        self.assertEqual(file_requests.finish(self.secret, ticket, 'a.pdf', 4), over)
        for person in OURS:
            base.as_user(person)
            self.assertEqual(file_requests.state('first@supplier.example'), {'state': 'declined'})
            self.assertEqual(file_requests.ask('first@supplier.example', confirmed=1), {'state': 'asked_before'})

    def test_only_with_the_code(self):
        self.assertEqual(request_public.decline(self.secret, None)['code'], 'ticket_ended')
        request_public.open_link(self.secret)
        self.assertEqual(request_public.decline(self.secret, 'x' * 43)['code'], 'ticket_ended')
        self.assertEqual(request_public.decline('x' * 43, 'x' * 43), {'ok': False, 'code': 'link_not_found'})
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Asked')

    def test_each_of_ours_reads_the_no_until_seen(self):
        self.assertEqual(request_public.decline(self.secret, self.ticket())['ok'], True)
        ident = self.row['name']
        for person in OURS[:2]:
            base.as_user(person)
            self.assertEqual(file_requests.news(), {'ok': True, 'news': [{'id': ident, 'event': 'declined', 'sender': SENDER, 'subject': 'Plan'}]})
            self.assertEqual(file_requests.seen(ident), {'ok': True})
            self.assertEqual(file_requests.news()['news'], [])
            self.assertEqual(file_requests.seen(ident), {'ok': False, 'code': 'not_found'})
        base.as_user(OURS[2])
        self.assertEqual(len(file_requests.news()['news']), 1)
        user('else@example.com')
        base.as_user('else@example.com')
        self.assertEqual((file_requests.news()['news'], file_requests.seen(ident)['code'], file_requests.seen('nothing')['code']),
                         ([], 'not_found', 'not_found'))
        base.as_user(CUSTOMER)
        for call in (file_requests.news, file_requests.seen):
            with self.assertRaises(fake.PermissionError):
                call()

    def beside(self):
        base.as_user(OURS[0])
        found = file_requests.state('first@supplier.example')['state']
        base.as_user('Guest')
        return found

    def test_a_locked_link_is_shown_as_locked(self):
        request_public.open_link(self.secret)
        wrong = f'{(int(the_code()) + 1) % 1000000:06d}'
        for _ in range(5):
            request_public.confirm(self.secret, wrong)
        self.assertEqual(self.beside(), 'locked')
        base.NOW[0] += timedelta(days=8)
        file_requests.sweep()
        self.assertEqual(self.beside(), 'locked')

    def test_a_virus_is_shown_until_a_clean_file_comes(self):
        upload(self.secret, b'VIRUS one')
        self.assertEqual(self.beside(), 'virus')
        base.NOW[0] += timedelta(minutes=2)
        upload(self.secret)
        self.assertEqual(self.beside(), 'received')

    def test_a_virus_and_nothing_after_it(self):
        upload(self.secret, b'VIRUS one')
        base.NOW[0] += timedelta(days=8)
        file_requests.sweep()
        self.assertEqual(self.beside(), 'virus')

    def test_a_virus_found_after_the_wait(self):
        scanner.silent = True
        upload(self.secret, b'VIRUS one')
        self.assertEqual(self.beside(), 'received')
        self.late()
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual(self.beside(), 'virus')
        self.assertEqual((sum('had a virus' in m['message'] for m in MAILS), self.sorry()), (3, []), 'a virus keeps its own mail')

    def test_a_second_virus_after_a_promise_is_told_too(self):
        upload(self.secret, b'VIRUS one')
        base.NOW[0] += timedelta(minutes=2)
        scanner.silent = True
        upload(self.secret, b'VIRUS two')
        self.late()
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual(sum('had a virus' in m['message'] for m in MAILS), 6)

    def late(self):
        base.NOW[0] += timedelta(minutes=61)
        file_requests.scan_waiting()

    @staticmethod
    def sorry():
        return [m for m in MAILS if 'could not accept' in m['message']]

    def test_our_people_always_hear_of_a_refusal_after_a_wait(self):
        for hour in (False, True):
            with self.subTest(hour):
                self.addCleanup(setup().stop)
                know()
                self.row, _ = arrive(people=OURS)
                base.as_user('Guest')
                scanner.silent = True
                upload(token(), name='<b>Plan.pdf')
                if hour:
                    self.late()
                scanner.silent = False
                with mock.patch.object(incoming, 'scan', lambda path: ('locked_archive', 'too deep')):
                    file_requests.scan_waiting()
                    file_requests.scan_waiting()
                self.assertEqual([m['recipients'] for m in self.sorry()], [[p] for p in OURS], 'once each')
        self.assertEqual(self.sorry()[0]['message'],
                         '<p>We could not accept -b-Plan.pdf. Please ask the sender for another file.</p>')
        self.assertEqual(self.sorry()[0]['headers']['In-Reply-To'], '<first@supplier.example>')

    def test_a_file_refused_at_once_is_between_the_sender_and_the_page(self):
        with mock.patch.object(incoming, 'scan', lambda path: ('locked_archive', 'too deep')):
            self.assertEqual(upload(self.secret)['code'], 'refused_kind')
        self.assertEqual((self.sorry(), self.beside()), ([], 'asked'))

    def test_a_file_refused_or_lost_after_the_wait_does_not_count_as_received(self):
        for lost in (False, True):
            with self.subTest(lost):
                self.addCleanup(setup().stop)
                know()
                self.row, _ = arrive(people=OURS)
                self.secret = token()
                base.as_user('Guest')
                scanner.silent = True
                upload(self.secret)
                self.late()
                scanner.silent = False
                if lost:
                    os.unlink(kept_files.place(self.row['name'], '.wait'))
                with mock.patch.object(incoming, 'scan', lambda path: ('locked_archive', 'too deep')):
                    file_requests.scan_waiting()
                self.assertEqual(self.beside(), 'refused')
                self.assertEqual(len(self.sorry()), 3)
                base.NOW[0] += timedelta(minutes=2)
                self.assertEqual(request_public.open_link(self.secret), {'ok': False, 'code': 'link_ended', 'person': 'Ravi'},
                                 'never "Your file was sent."')
                base.as_user(OURS[0])
                self.assertEqual(file_requests.ask('first@supplier.example'), {'state': 'asked_before'})

    def test_the_words_from_outside_are_plain_and_short(self):
        self.assertEqual(asks.plain('  Ku\u202emar\r\n\x00 <b>\u200b ', 80), 'Kumar <b>')
        self.assertEqual(asks.plain('x' * 200, 80), 'x' * 79 + '\u2026')
        self.assertEqual(asks.plain(None, 80), '')

    def test_the_news_name_the_sender_and_the_mail(self):
        for given, shown in (('Kumar <vendor@supplier.example>', 'Kumar'), (SENDER, SENDER),
                             ('"\u202eravi@example.com" <vendor@supplier.example>', SENDER)):
            with self.subTest(given):
                self.addCleanup(setup().stop)
                know()
                mail = asks.read_mail(raw_mail(sender=given, subject='Drawings\u202e for gate 4'), asks.file_hosts())
                file_requests.arrived(mail, [asks.read_slip(raw_slip(), KEY)])
                self.secret = token()
                request_public.decline(self.secret, self.ticket())
                base.as_user(OURS[0])
                self.assertEqual([(n['sender'], n['subject']) for n in file_requests.news()['news']], [(shown, 'Drawings for gate 4')])

    # ---- reminders

    def later(self, **time):
        base.NOW[0] += timedelta(**time)
        file_requests.remind()

    @staticmethod
    def reminders():
        return [m for m in MAILS if 'automatic reminder' in m['message']]

    def test_two_reminders_a_day_apart_each_once(self):
        self.later(hours=23, minutes=59)
        self.assertEqual(self.reminders(), [])
        self.later(minutes=2)
        file_requests.remind()
        self.assertEqual(len(self.reminders()), 1)
        self.later(hours=23, minutes=58)
        self.assertEqual(len(self.reminders()), 1)
        self.later(minutes=3)
        for _ in range(4):
            self.later(days=1)
        first, second = self.reminders()
        self.assertEqual((first['recipients'], first['reply_to'], first['headers']['In-Reply-To']),
                         ([SENDER], OURS[0], '<first@supplier.example>'))
        self.assertIn('auto-', first['auto_submitted'])
        self.assertTrue(first['redact_message_after_send'])
        self.assertEqual(re.sub(r'<[^>]+>', '|', first['message']),
                         '|This is an automatic reminder. Ravi is still waiting for the file.||Please upload it here: |'
                         f'https://erp.example.com/file-request#{self.secret}'
                         "|||If you do not want to send it, open the link and choose 'I will not send it'. We will tell Ravi.|")
        ids = {MAILS[0]['message_id'], first['message_id'], second['message_id']}
        self.assertEqual(len(ids), 3)
        self.assertTrue(all(i.startswith(asks.REPLY_MARK) for i in ids))
        self.assertEqual(kinds().count('Reminder sent'), 2)

    def test_the_reminder_s_link_works_and_is_stored_nowhere(self):
        self.later(hours=25)
        self.assertEqual(token(), self.secret)
        self.assertEqual(upload(self.secret), {'ok': True})
        self.assertNotIn(self.secret, str(base.TABLES[asks.DOCTYPE]) + str(base.TABLES[asks.EVENT]))

    def test_no_reminder_once_it_is_over(self):
        def uploaded():
            upload(self.secret)

        def waiting():
            scanner.silent = True
            upload(self.secret)

        def declined():
            request_public.decline(self.secret, self.ticket())

        def locked():
            row = file_requests._lock(self.row['name'])
            file_requests._close(row, asks.LOCKED)

        def by_mail():
            arrive(people=OURS[:1], ident='answer@x.example', text='Here.', files=[('Plan.pdf', b'%PDF')],
                   In_Reply_To=f"<{MAILS[0]['message_id']}>")
        for step in (uploaded, waiting, declined, locked, by_mail):
            with self.subTest(step.__name__):
                self.addCleanup(setup().stop)
                know()
                self.row, _ = arrive(people=OURS)
                self.secret = token()
                base.as_user('Guest')
                step()
                self.later(hours=25)
                self.later(hours=25)
                self.assertEqual(self.reminders(), [])

    def test_not_after_the_end_and_not_while_the_file_is_being_sent(self):
        settings = base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]
        settings['file_request_days'] = 1
        know(outside='two@supplier.example')
        arrive(people=OURS[:1], sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
        base.TABLES[asks.DOCTYPE][self.row['name']]['state'] = 'Noticed'
        self.later(hours=25)
        self.assertEqual(self.reminders(), [])
        base.TABLES[asks.DOCTYPE][self.row['name']]['state'] = 'Asked'
        self.ticket()
        file_requests.remind()
        self.assertEqual(self.reminders(), [])
        self.later(hours=3)
        self.assertEqual(len(self.reminders()), 1)

    def test_the_settings_of_the_reminders(self):
        settings = base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]
        settings['file_request_reminders'] = 0
        self.later(hours=25)
        self.assertEqual(self.reminders(), [])
        settings['file_request_reminders'], settings['file_request_reminder_hours'] = 1, 48
        know(outside='two@supplier.example')
        arrive(people=OURS[:1], sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
        self.later(hours=47)
        self.assertEqual(self.reminders(), [])
        self.later(hours=2)
        self.later(hours=49)
        self.assertEqual([m['recipients'] for m in self.reminders()], [['two@supplier.example']])

    def test_a_request_asked_by_a_person_is_reminded_too(self):
        arrive(people=OURS, sender=STRANGER, ident='s@x.example', text='https://we.tl/3')
        base.as_user(OURS[1])
        file_requests.ask('s@x.example', confirmed=1)
        self.later(hours=25)
        mine = [m for m in self.reminders() if m['recipients'] == [STRANGER]]
        self.assertEqual(len(mine), 1)
        self.assertIn('Priya is still waiting', mine[0]['message'])

    def test_reminders_and_the_three_a_day_do_not_count_against_each_other(self):
        for n in range(2):
            arrive(people=OURS, ident=f'{n}@x.example', text=f'https://we.tl/n{n}')
        self.later(hours=25)
        self.assertEqual(len(self.reminders()), 3, 'more than three mails to the sender in this day are no matter')
        for n in range(4):
            arrive(people=OURS, ident=f'b{n}@x.example', text=f'https://we.tl/b{n}')
        self.assertEqual(sum(r['state'] == 'Asked' for r in base.TABLES[asks.DOCTYPE].values()), 6, 'three each day')

    def test_a_reminder_that_fails_is_sent_later_and_stops_no_other(self):
        know(outside='two@supplier.example')
        arrive(people=OURS[:1], sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
        transactions(self)
        real = request_mail.remind

        def remind(doc, *more):
            if doc.name == self.row['name']:
                raise RuntimeError('the queue')
            return real(doc, *more)
        with mock.patch.object(request_mail, 'remind', remind):
            self.later(hours=25)
        self.assertEqual([m['recipients'] for m in self.reminders()], [['two@supplier.example']])
        file_requests.remind()
        file_requests.remind()
        self.assertEqual(len(self.reminders()), 2)

    def test_two_workers_send_one(self):
        base.NOW[0] += timedelta(hours=25)
        other = []

        def lock(name, real=file_requests._lock):
            if not other:       # the other worker was here first
                other.append(1)
                file_requests.remind()
            return real(name)
        with mock.patch.object(file_requests, '_lock', lock):
            file_requests.remind()
        self.assertEqual(len(self.reminders()), 1)

    def test_a_request_whose_link_cannot_be_made_again_gets_none(self):
        base.TABLES[asks.DOCTYPE][self.row['name']]['token_digest'] = 'of an earlier key'
        self.later(hours=25)
        self.assertEqual((self.reminders(), base.TABLES[asks.DOCTYPE][self.row['name']]['remind_utc']), ([], None))

    def test_a_machine_s_answer_to_a_reminder_starts_nothing(self):
        self.later(hours=25)
        mine, count = self.reminders()[0]['message_id'], len(MAILS)
        for n, more in enumerate(({'Auto_Submitted': 'auto-replied'}, {'sender': 'mailer-daemon@supplier.example'},
                                  {'slip': {'envelope': ''}}, {})):
            arrive(people=OURS[:1], ident=f'r{n}@x.example', text=f'I am away. https://we.tl/away{n}',
                   In_Reply_To=f'<{mine}>', References=f'<{mine}>', **more)
        self.assertEqual(len(MAILS), count)

    def test_a_code_that_could_not_be_mailed_now_is_never_mailed_later(self):
        for works in ('no', 'held'):
            QueueRow.works = works
            self.assertEqual(request_public.open_link(self.secret)['code'], 'mail_failed', works)
            row = [r for r in base.TABLES['Email Queue'].values() if r['to'] == [SENDER]][-1]
            self.assertEqual(row['status'], 'Error', works)
            self.assertFalse(base.TABLES[asks.DOCTYPE][self.row['name']]['code_digest'])
        QueueRow.works = 'yes'
        self.assertEqual(upload(self.secret), {'ok': True})

    def test_a_request_that_ends_while_the_code_is_mailed_stays_ended(self):
        def meanwhile():
            base.TABLES[asks.DOCTYPE][self.row['name']].update(state='Locked', code_digest=None)
        with mock.patch.object(QueueRow, 'meanwhile', staticmethod(meanwhile)):
            request_public.open_link(self.secret)
        row = base.TABLES[asks.DOCTYPE][self.row['name']]
        self.assertEqual((row['state'], row['code_digest']), ('Locked', None))

    def test_the_trail_has_the_upload_before_the_scan(self):
        import hashlib
        scanner.silent = True
        fake.local.request = types.SimpleNamespace()
        self.addCleanup(lambda: setattr(fake.local, 'request', None))
        with mock.patch.object(service, '_visitor', lambda: ('203.0.113.9', 'A browser')):
            self.assertEqual(upload(self.secret), {'ok': True})
        found = [e for e in base.TABLES[asks.EVENT].values() if e['kind'] == 'Uploaded']
        self.assertEqual([(e['outcome'], e['sha256'], e['size'], e['address'], e['user_agent']) for e in found],
                         [('Plan.pdf', hashlib.sha256(b'%PDF-1.7 plan').hexdigest(), 13, '203.0.113.9', 'A browser')])
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual(kinds().count('Uploaded'), 1)
        self.assertEqual(kinds()[-2:], ['Kept', 'Told'])

    def test_the_trail_has_the_upload_of_a_refused_file_and_of_a_program_that_stops_in_the_scan(self):
        transactions(self)
        upload(self.secret, b'MZ program')
        self.assertEqual(kinds()[-2:], ['Uploaded', 'Refused'])
        base.NOW[0] += timedelta(minutes=2)
        with mock.patch.object(incoming, 'check', side_effect=MemoryError), self.assertRaises(MemoryError):
            upload(self.secret)
        fake.db.rollback()
        self.assertEqual(kinds()[-1], 'Uploaded')
        file_requests.scan_waiting()
        self.assertEqual(len(base.TABLES[asks.KEPT]), 1, 'the file was not lost')
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Received')

    def test_a_failed_notice_does_not_lose_the_file(self):
        scanner.silent = True
        upload(self.secret)
        know(outside='two@supplier.example')
        arrive(people=OURS[:1], sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
        base.as_user('Guest')
        upload(token(), b'%PDF second', 'Second.pdf')
        scanner.silent = False
        transactions(self)
        real = request_mail.tell

        def tell(doc, text):
            if doc.name == self.row['name']:
                raise RuntimeError('the mail could not be queued')
            return real(doc, text)
        with mock.patch.object(request_mail, 'tell', tell):
            file_requests.scan_waiting()
        self.assertEqual([k['file_name'] for k in base.TABLES[asks.KEPT].values()], ['Second.pdf'], 'one bad file stops no other')
        self.assertEqual(len(stored()), 2, 'the first still waits; its copy under the lost record is gone')
        file_requests.scan_waiting()
        self.assertEqual(len(base.TABLES[asks.KEPT]), 2)
        self.assertEqual([n.rpartition('.')[2] for n in stored()], ['file', 'file'])
        for row in base.TABLES[asks.KEPT].values():
            self.assertTrue(os.path.exists(kept_files.path(row['name'])))

    def test_the_page_never_takes_more_than_the_scanner_reads(self):
        base.TABLES[rules.SETTINGS_DOCTYPE][rules.SETTINGS_DOCTYPE]['file_request_max_mb'] = 500
        request_public.open_link(self.secret)
        self.assertEqual(request_public.confirm(self.secret, the_code())['max_mb'], 100)

    def test_a_test_copy_mails_a_code_only_to_its_short_list(self):
        fake.conf['cloud_test_copy'] = 1
        self.addCleanup(fake.conf.pop, 'cloud_test_copy', None)
        self.assertEqual(request_public.open_link(self.secret)['code'], 'mail_failed')

    def test_names_from_outside_are_harmless_in_our_mails(self):
        upload(self.secret, name='<img src=x>&.pdf')
        self.assertNotIn('<img', MAILS[-1]['message'])


class Answered(Case):
    """The sender answers our request with the file itself."""

    def setUp(self):
        super().setUp()
        know()
        self.row, _ = arrive(people=OURS)
        self.ours = MAILS[0]['message_id']

    def answer(self, files, **more):
        return arrive(people=OURS[:1], ident='answer@x.example', text='Here.', files=files, In_Reply_To=f'<{self.ours}>',
                      **more)[1]

    def test_everybody_of_the_first_mail_is_told(self):
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF')]))
        self.assertEqual([m['recipients'] for m in MAILS[1:]], [[p] for p in OURS])
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Received')
        self.answer([('Plan.pdf', b'%PDF')])
        self.assertEqual(len(MAILS), 4, 'the same file again tells nobody')

    def test_a_later_mail_in_the_thread_is_nobody_else_s_business(self):
        arrive(people=OURS[:1], ident='private@x.example', text='Only for you.', files=[('Salary.pdf', b'%PDF')],
               References=f'<first@supplier.example> <{self.ours}>', In_Reply_To='<colleague@example.com>')
        self.assertEqual((base.TABLES[asks.KEPT], len(MAILS)), ({}, 1))

    def test_an_answer_to_a_reminder_counts_too(self):
        base.NOW[0] += timedelta(hours=25)
        file_requests.remind()
        self.ours = MAILS[-1]['message_id']
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF')]))
        self.assertEqual(len(base.TABLES[asks.KEPT]), 1)

    def test_only_while_the_request_waits(self):
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF')]))
        self.answer([('Other.pdf', b'%PDF other')])
        self.assertEqual(len(base.TABLES[asks.KEPT]), 1, 'it has been answered')

    def test_not_after_its_time(self):
        base.NOW[0] += timedelta(days=8)
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF')]))
        self.assertEqual(base.TABLES[asks.KEPT], {})

    def test_not_a_machine_s_answer_and_not_very_many_files(self):
        self.answer([('Plan.pdf', b'%PDF')], Auto_Submitted='auto-replied')
        self.assertEqual(base.TABLES[asks.KEPT], {})
        self.answer([(f'{n}.pdf', b'%%PDF %d' % n) for n in range(12)])
        self.assertEqual(len(base.TABLES[asks.KEPT]), 10)
        self.assertIn('too_many_files', [e['outcome'] for e in base.TABLES[asks.EVENT].values()])

    def test_a_scanner_that_goes_away_between_two_files_loses_none(self):
        real, calls = incoming.scan, []

        def scan(path, *more, **values):
            calls.append(path)
            return (incoming.NOT_SCANNED, 'away') if len(calls) == 2 else real(path, *more, **values)
        files = [('a.pdf', b'%PDF a'), ('b.pdf', b'%PDF b')]
        with mock.patch.object(incoming, 'scan', scan):
            self.assertTrue(self.answer(files))
            self.assertEqual(base.TABLES[asks.KEPT], {}, 'both wait')
            file_requests.scan_waiting()
        self.assertEqual(sorted(k['file_name'] for k in base.TABLES[asks.KEPT].values()), ['a.pdf', 'b.pdf'])
        self.assertEqual(kinds().count('Attached to an answer'), 2)

    def test_only_the_asked_sender_with_a_checked_address(self):
        self.answer([('Plan.pdf', b'%PDF')], slip={'dmarc': 'fail'})
        self.answer([('Plan.pdf', b'%PDF')], sender=STRANGER)
        self.assertEqual((len(MAILS), base.TABLES[asks.KEPT]), (1, {}))

    def test_a_virus_or_a_program_is_not_kept(self):
        self.answer([('a.pdf', b'VIRUS'), ('b.exe', b'x')])
        self.assertEqual(base.TABLES[asks.KEPT], {})
        self.assertEqual(sum('virus' in m['message'] for m in MAILS), 3)

    def test_its_files_wait_for_the_scanner_as_long_as_it_takes(self):
        scanner.silent = True
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF one'), ('b.exe', b'x'), ('Two.pdf', b'%PDF two')]))
        self.assertEqual(base.TABLES[asks.DOCTYPE][self.row['name']]['state'], 'Received')
        base.NOW[0] += timedelta(days=30)
        file_requests.scan_waiting()
        self.assertEqual(MAILS[-1]['message'], ''.join(
            f'<p>The sender uploaded {n}. We are still checking it for viruses. You will get it when the check is done.</p>'
            for n in ('Plan.pdf', 'Two.pdf')))
        self.assertEqual(len(MAILS), 4, 'one mail for each of ours')
        scanner.silent = False
        file_requests.scan_waiting()
        self.assertEqual([(k['file_name'], k['source']) for k in base.TABLES[asks.KEPT].values()],
                         [(n, 'Attached to an answer') for n in ('Plan.pdf', 'Two.pdf')])
        self.assertEqual([n.rpartition('.')[2] for n in stored()], ['file', 'file'])

    def test_a_scanner_that_is_away_is_asked_once_in_a_run_whatever_a_mail_brings(self):
        scanner.silent = True
        files = [(f'{n}.pdf', b'%%PDF %d' % n) for n in range(10)]
        run = incoming.Run()
        scanner.pings = scanner.scans = 0
        mail = asks.read_mail(raw_mail(ident='answer@x.example', text='Here.', files=files, In_Reply_To=f'<{self.ours}>'),
                              asks.file_hosts())
        slip = asks.read_slip(raw_slip(ident='answer@x.example'), KEY)
        with mock.patch.object(file_requests, '_waiting_max', lambda: 3):
            for _ in range(3):
                self.assertFalse(file_requests.arrived(mail, [slip], timedelta(0), run))
            file_requests.scan_waiting(run)
        self.assertEqual((scanner.pings, scanner.scans, stored()), (1, 0, []))
        self.assertTrue(file_requests.arrived(mail, [slip], timedelta(0), run), 'with room they wait here')
        self.assertEqual((scanner.scans, len(stored())), (0, 10))

    def test_a_scanner_that_hangs_holds_a_run_for_a_limited_time(self):
        clock, asked = [0.0], []

        def scan(path):
            asked.append(path)
            clock[0] += 45
            return incoming.NOT_SCANNED, 'timeout'
        with mock.patch.object(incoming.time, 'monotonic', lambda: clock[0]), mock.patch.object(incoming, 'scan', scan):
            run = incoming.Run()
            self.answer([(f'{n}.pdf', b'%%PDF %d' % n) for n in range(10)], run=run)
            file_requests.scan_waiting(run)
        self.assertLessEqual(clock[0], 90)
        self.assertEqual(len(stored()), 10, 'none is lost')

    def test_without_room_the_mail_waits_and_the_request_stays_open(self):
        scanner.silent = True
        with mock.patch.object(file_requests, '_waiting_max', lambda: 3):
            for _ in range(9):
                self.assertFalse(self.answer([('Plan.pdf', b'%PDF')]))
                self.assertEqual(stored(), [])
                base.NOW[0] += timedelta(hours=20)
                file_requests.sweep()
                file_requests.remind()
        self.assertEqual(len(MAILS), 1, 'no reminder for a file that came')
        scanner.silent = False
        self.assertTrue(self.answer([('Plan.pdf', b'%PDF')]))
        self.assertEqual(len(base.TABLES[asks.KEPT]), 1)


# ---------- the kept file ----------

class Kept(Case):
    def setUp(self):
        super().setUp()
        know()
        arrive(people=OURS)
        base.as_user('Guest')
        upload(token())
        self.row = next(iter(base.TABLES[asks.KEPT].values()))
        self.link = link_in(MAILS[-1])

    def test_who_has_a_mailbox_of_the_mail_opens_it_and_nobody_else(self):
        """Owner, 29 December 2026; replaces "any signed-in colleague with the link"."""
        user('new@example.com')
        self.boxes.add('new@example.com')
        self.assertEqual(kept_files.open_file(self.link, 'new@example.com'), (None, 'not_recipient'))
        self.boxes.accounts.pop(OURS[0])
        self.boxes.add(OURS[0], days=1)
        self.assertEqual(kept_files.open_file(self.link, OURS[0]), (None, 'not_recipient'), 'the same address, given to somebody new')
        self.boxes.away = True
        self.boxes.changed()
        self.assertEqual(kept_files.open_file(self.link, OURS[1]), (None, 'mailbox_unknown'))

    def test_administrators_hear_that_no_file_opens_also_when_nothing_waits(self):
        """Without the login that lists the mailboxes everybody would be shut out, and nobody would know."""
        _, told = self.alerts()
        fake.cache.delete_value(mail_arrivals.UNKNOWN_FROM)
        self.addCleanup(fake.cache.delete_value, mail_arrivals.UNKNOWN_FROM)
        mail_arrivals.settle()
        self.assertEqual(told, [])
        self.boxes.away = True
        for seconds in (0, 400):
            self.boxes.changed()
            with mock.patch.object(mail_arrivals.time, 'time', lambda now=time.time() + seconds: now):
                mail_arrivals.settle()
        self.assertEqual(told, [('mail-files-boxes', 'open')])
        self.boxes.away = False
        self.boxes.changed()
        mail_arrivals.settle()
        self.assertEqual(told[-1], ('mail-files-boxes', 'resolved'))

    def test_a_request_from_before_the_rule_follows_it_too(self):
        from erpnext_drive_integrations.file_links import who_opens
        row = next(iter(base.TABLES[asks.DOCTYPE].values()))
        row.update(boxes=None, boxes_wait=0)
        user('new@example.com')
        self.boxes.add('new@example.com')
        self.assertEqual(kept_files.open_file(self.link, OURS[0]), (None, 'mailbox_unknown'), 'not looked up at an opening')
        with mock.patch.object(fake, 'get_all', lambda kind, **k: [dict(row)] if kind == asks.DOCTYPE else []), \
                mock.patch.object(fake.db, 'set_value', lambda kind, name, values, **k: row.update(values), create=True):
            self.assertEqual(who_opens.settle_old(), 1)
        mail_arrivals.settle()
        self.assertEqual(kept_files.open_file(self.link, 'new@example.com'), (None, 'not_recipient'))
        kept_files.open_file(self.link, OURS[0])[1].close()

    def test_a_second_delivery_brings_its_recipients_in(self):
        user('new@example.com')
        self.boxes.add('new@example.com')
        arrive(people=(*OURS, 'new@example.com'))
        kept_files.open_file(self.link, 'new@example.com')[1].close()

    def test_each_opening_is_recorded(self):
        for name in (OURS[1], OURS[0]):
            row, stream = kept_files.open_file(self.link, name)
            with stream:
                self.assertEqual(stream.read(), b'%PDF-1.7 plan')
        opened = [e for e in base.TABLES[asks.EVENT].values() if e['kind'] == 'Opened']
        self.assertEqual([e['by'] for e in opened], [OURS[1], OURS[0]])

    def test_no_record_shows_what_opens_a_file(self):
        """A System Manager reads every field of a record through /api/resource, hidden ones too."""
        everything = json.dumps(base.TABLES, default=str)
        self.assertNotIn(self.link, everything)
        for doctype in TYPES:
            for row in base.TABLES[doctype].values():
                for value in map(str, row.values()):
                    self.assertEqual(kept_files.open_file(value, OURS[0])[0], None, value)
        self.assertNotIn('Opened', kinds())

    def test_every_mail_of_a_request_leaves_the_queue_empty_once_sent(self):
        self.assertGreater(len(MAILS), 4)
        self.assertEqual({bool(m['redact_message_after_send']) for m in MAILS}, {True})

    def test_the_name_of_the_record_is_no_way_through_the_archive(self):
        """An administrator reads the record's name in a list. The archive speaks only to who held the link."""
        user('admin@example.com')
        name, kind = self.row['name'], links.Links()
        self.assertFalse(kind.may_open(name, 'admin@example.com'))
        kept_files.open_file(self.link, OURS[0])[1].close()
        self.assertTrue(kind.may_open(name, OURS[0]))
        self.assertFalse(kind.may_open(name, 'admin@example.com'))
        base.as_user('admin@example.com')
        self.assertEqual(kind.open_path(name), '')
        base.as_user(OURS[0])
        mine = kind.open_path(name)
        self.assertRegex(mine, r'^/received-file\?id=[A-Za-z0-9_-]{20,140}$')
        mine = mine.partition('=')[2]
        self.assertNotIn(self.link, mine)
        kept_files.open_file(mine, OURS[0])[1].close()
        for who, link in (('admin@example.com', mine), (OURS[0], mine[:-1] + ('0' if mine[-1] != '0' else '1')),
                          (OURS[0], name + '_' + '0' * 64), (OURS[0], 'other_' + mine.partition('_')[2])):
            self.assertEqual(kept_files.open_file(link, who), (None, 'file_not_found'))
        # They leave: their own address ends with their account.
        base.TABLES['User'][OURS[0]]['enabled'] = 0
        self.assertEqual(kept_files.open_file(mine, OURS[0]), (None, 'not_company'))
        self.assertFalse(kind.may_open(name, OURS[0]))

    def page(self, who, ident='', cookie=''):
        """The page as Frappe asks for it: the answer with the file, or what the page shows."""
        base.as_user(who)
        fake.local.response_headers, self.cookies = {}, {}
        fake.local.form_dict = fake.form_dict = {'id': ident} if ident else {}
        fake.sessions = types.SimpleNamespace(get_csrf_token=lambda: 'csrf')
        context = types.SimpleNamespace()
        shown = types.SimpleNamespace(TemplatePage=lambda path, status: types.SimpleNamespace(render=lambda: received_file.get_context(context)))
        jar = types.SimpleNamespace(set_cookie=lambda name, value, **how: self.cookies.update({name: (value, how)}),
                                    delete_cookie=lambda name: self.cookies.update({name: None}))
        asked = types.SimpleNamespace(cookies={received_file.COOKIE: cookie} if cookie else {})
        page = received_file.Page('received_file', 200)
        self.assertTrue(page.can_render())
        with mock.patch.dict(sys.modules, {'frappe.website.page_renderers.template_page': shown}), \
                mock.patch.object(fake, 'request', asked, create=True), mock.patch.object(fake, 'flags', types.SimpleNamespace(), create=True), \
                mock.patch.object(fake, 'Redirect', Redirected, create=True), \
                mock.patch.object(fake.local, 'cookie_manager', jar, create=True), \
                mock.patch.object(public, '_file_response', lambda stream, name, size: (stream.read(), stream.close(), name)[::2]):
            try:
                return page.render()
            except Redirected as error:
                return error.args[0], fake.flags.redirect_location

    def test_the_page_hands_over_a_colleagues_file_too_and_every_failure_is_a_sentence(self):
        from erpnext_drive_integrations.file_links import own_people
        logged = []
        ident = 'c' * 43
        for answer, code, status in ((({'file_name': 'Offer.pdf', 'size': 3}, io.BytesIO(b'abc')), None, None),
                                     ((None, 'no_access'), 'no_access', 403), ((None, 'mailbox_unknown'), 'mailbox_unknown', 503),
                                     ((None, 'file_changed'), 'link_ended', 404), ((None, 'drive_unavailable'), 'drive_unavailable', 503),
                                     (type('Busy', (Exception,), {'http_status_code': 429})(ident), 'rate_limited', 429),
                                     (RuntimeError(ident), 'failed', 503)):
            opens = mock.Mock(side_effect=answer if isinstance(answer, Exception) else [answer])
            with mock.patch.object(service, 'feature_on', lambda: True), mock.patch.object(service, 'company_link', lambda token: token == ident), \
                    mock.patch.object(own_people, 'open_file', opens), \
                    mock.patch.object(fake, 'log_error', lambda **row: logged.append(row), create=True):
                shown = self.page(OURS[0], ident)
            if code:
                self.assertEqual((shown.code, shown.http_status_code), (code, status))
            else:
                self.assertEqual(shown, (b'abc', 'Offer.pdf'))
        self.assertEqual([row['title'] for row in logged], ['File links: a file could not be handed over'])
        self.assertNotIn(ident, str(logged))

    def test_the_page_hands_the_file_over_itself(self):
        transactions(self)
        self.assertEqual(self.page(OURS[1], self.link), (b'%PDF-1.7 plan', self.row['file_name']))
        fake.db.rollback()
        self.assertEqual([e['by'] for e in base.TABLES[asks.EVENT].values() if e['kind'] == 'Opened'], [OURS[1]])
        self.assertNotIn('id', fake.form_dict)
        self.assertFalse(received_file.Page('file_request').can_render())
        self.assertEqual(scope_of_hooks()['page_renderer'], [f'{received_file.__name__}.Page'])

    def test_the_way_through_the_sign_in_carries_no_id(self):
        for ident, kept in ((self.link, True), ('../../x', False), ('', False)):
            self.assertEqual(self.page('Guest', ident), (302, '/login?redirect-to=%2Freceived-file'))
            self.assertEqual(received_file.COOKIE in self.cookies, kept, ident)
        self.page('Guest', self.link)
        value, how = self.cookies[received_file.COOKIE]
        self.assertEqual((value, how), (self.link, {'secure': True, 'httponly': True, 'max_age': 600}))
        self.page('Guest', cookie=self.link)
        self.assertEqual(self.cookies, {}, 'it waits for the sign-in')
        self.assertEqual(self.page(OURS[0], cookie=self.link)[0], b'%PDF-1.7 plan')
        self.assertEqual(self.cookies, {received_file.COOKIE: None}, 'used once')
        self.assertEqual(self.page(OURS[0], 'x' * 43, cookie=self.link).code, 'file_not_found', 'the address counts first')
        self.assertEqual(self.page(OURS[0], cookie='"><script>').code, 'file_not_found')

    def test_the_page_when_the_file_cannot_be_handed_over(self):
        shown = self.page(CUSTOMER, self.link)
        self.assertEqual((shown.code, shown.http_status_code, shown.file), ('not_company', 404, ''))
        Path(kept_files.path(self.row['name'])).write_bytes(b'something else')
        shown = self.page(OURS[0], self.link)
        self.assertEqual((shown.code, shown.http_status_code, shown.file), ('file_changed', 503, ''))

    def test_who_comes_with_the_link_while_the_file_is_away_may_ask_for_it(self):
        old_files.leave_entry(self.row['name'], self.row['sha256'], self.row['size'])
        self.assertFalse(old_files.may_open(self.row['name'], OURS[1]))
        self.assertEqual(self.page(OURS[1], 'x' * 43).code, 'file_not_found')
        self.assertFalse(old_files.may_open(self.row['name'], OURS[1]))
        transactions(self)
        self.assertEqual(self.page(OURS[1], self.link).file, self.row['name'])
        fake.db.rollback()          # what Frappe does after a GET: only what was committed stays
        self.assertTrue(old_files.may_open(self.row['name'], OURS[1]))
        self.page(OURS[1], self.link)
        mine = [e for e in base.TABLES[asks.EVENT].values() if e.get('by') == OURS[1] and e['kind'] == 'Link opened']
        self.assertEqual(len(mine), 1, 'noted once')
        self.assertEqual(fake.local.response_headers['Referrer-Policy'], 'no-referrer')
        self.assertNotIn('id', fake.form_dict, 'an error log of this call shows no id')

    def test_rows_with_a_readable_id_are_converted_and_their_links_still_work(self):
        from erpnext_drive_integrations.file_links.patches import link_digests
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE `tabKept Mail File` (name TEXT, link_id TEXT UNIQUE, link_digest TEXT UNIQUE, modified TEXT)')
        db.execute('CREATE TABLE `tabEmail Queue` (name TEXT, reference_doctype TEXT, status TEXT, message TEXT)')
        db.executemany('INSERT INTO `tabKept Mail File` VALUES (?,?,?,?)', [
            ('a', self.link, None, 'm1'), ('b', 'B' * 43, None, 'm2'), ('c', None, 'c' * 64, 'm3')])
        db.executemany('INSERT INTO `tabEmail Queue` VALUES (?,?,?,?)', [
            ('1', asks.DOCTYPE, 'Sent', self.link), ('2', asks.DOCTYPE, 'Not Sent', self.link), ('3', 'Other', 'Sent', 'text')])
        columns = ['name', 'link_id', 'link_digest']
        with mock.patch.object(fake.db, 'sql', lambda q, v=(): db.execute(q.replace('%s', '?'), v).fetchall(), create=True), \
                mock.patch.object(fake.db, 'get_table_columns', lambda doctype: columns, create=True):
            for _ in range(2):
                link_digests.execute()
                self.assertEqual(db.execute('SELECT * FROM `tabKept Mail File` ORDER BY name').fetchall(), [
                    ('a', None, self.row['link_digest'], 'm1'), ('b', None, kept_files.digest('B' * 43), 'm2'),
                    ('c', None, 'c' * 64, 'm3')])
                self.assertEqual([r[0] for r in db.execute('SELECT message FROM `tabEmail Queue` ORDER BY name')],
                                 ['', self.link, 'text'], 'a mail that waits still needs its text')
            columns.remove('link_id')
            link_digests.execute()      # a new site never had the field

    def test_nobody_else_does(self):
        user('left@example.com', enabled=0)
        for name in ('Guest', None, CUSTOMER, 'left@example.com', 'nobody@example.com'):
            self.assertEqual(kept_files.open_file(self.link, name), (None, 'not_company'), name)
        for link in ('x' * 43, '', None, self.row['name'], {'$ne': ''}, self.link + 'x'):
            self.assertEqual(kept_files.open_file(link, OURS[0]), (None, 'file_not_found'), link)
        self.assertNotIn('Opened', kinds())

    def test_changed_bytes_are_not_handed_out(self):
        Path(kept_files.path(self.row['name'])).write_bytes(b'something else')
        self.assertEqual(kept_files.open_file(self.link, OURS[0]), (None, 'file_changed'))

    def test_the_record_s_name_is_the_only_path(self):
        for name in ('../x', 'a/b', '', 'a' * 200, 'x.file'):
            with self.assertRaises(ValueError):
                kept_files.place(name)

    def test_kept_as_long_as_mail_and_then_gone_with_everything(self):
        fake.conf['cloud_file_requests'] = {'keep_days': 2557}
        self.addCleanup(fake.conf.pop, 'cloud_file_requests', None)
        base.NOW[0] += timedelta(days=2556)
        file_requests.sweep()
        self.assertEqual(len(base.TABLES[asks.KEPT]), 1)
        base.NOW[0] += timedelta(days=2)
        file_requests.sweep()
        self.assertEqual([base.TABLES[t] for t in TYPES], [{}, {}, {}, {}])
        self.assertEqual(os.listdir(os.path.join(site, 'private', 'file_requests')), [])

    def test_a_left_over_of_the_archive_s_way_back_goes_too(self):
        Path(kept_files.place(self.row['name'], '.back')).write_bytes(b'half')
        base.NOW[0] += timedelta(days=2558)
        file_requests.sweep()
        self.assertEqual(stored(), [])

    def test_the_bytes_are_on_the_disk_before_the_record_says_so(self):
        done = []
        real, replace, link = os.fsync, os.replace, os.link
        content = Path(kept_files.path(self.row['name'])).read_bytes()
        old_files.leave_entry(self.row['name'], self.row['sha256'], self.row['size'])
        with mock.patch.object(os, 'fsync', lambda fd: (done.append('sync'), real(fd))[1]), \
                mock.patch.object(os, 'replace', lambda a, b: (done.append('name'), replace(a, b))[1]), \
                mock.patch.object(os, 'link', lambda a, b: (done.append('name'), link(a, b))[1]), \
                mock.patch.object(kept_files, 'sync_folder', lambda path: done.append('folder')):
            old_files.put_back(self.row['name'], iter([content]), self.row['sha256'], self.row['size'])
            self.assertEqual(done, ['sync', 'name', 'folder'])
            done.clear()
            know(outside='two@supplier.example')
            arrive(sender='two@supplier.example', ident='2@x.example', text='https://we.tl/2')
            upload(token(), b'%PDF two')
            self.assertEqual(done[-3:], ['sync', 'name', 'folder'])

    def test_mails_nobody_was_asked_for_are_kept_for_days_only(self):
        noticed, _ = arrive(sender=STRANGER, ident='n@x.example', text='https://we.tl/n')
        base.NOW[0] += timedelta(days=29)
        file_requests.sweep()
        self.assertIn(noticed['name'], base.TABLES[asks.DOCTYPE])
        base.NOW[0] += timedelta(days=2)
        file_requests.sweep()
        self.assertNotIn(noticed['name'], base.TABLES[asks.DOCTYPE])
        self.assertEqual(kinds(noticed['name']), [])
        self.assertEqual(len(base.TABLES[asks.DOCTYPE]), 1, 'the answered request stays as long as mail')

    def test_a_shorter_keeping_time_than_a_year_is_not_taken(self):
        for value, days in ((None, 2557), (10, 2557), ('x', 2557), (365, 365), ('4000', 4000)):
            with mock.patch.dict(fake.conf, {'cloud_file_requests': {'keep_days': value}}):
                self.assertEqual(intake.keep_days(), days)

    def test_the_archive_takes_and_brings_back_the_exact_bytes(self):
        name, sha, size = self.row['name'], self.row['sha256'], self.row['size']
        later = base.NOW[0] + timedelta(days=1)
        self.assertEqual([f['id'] for f in old_files.old_files(later, '', 50)], [name])
        self.assertEqual(old_files.old_files(later, name, 50), [])
        with old_files.open_file(name) as stream:
            content = stream.read()
        with self.assertRaises(Exception):
            old_files.leave_entry(name, '0' * 64, size)
        old_files.leave_entry(name, sha, size)
        old_files.leave_entry(name, sha, size)
        self.assertEqual(old_files.look(name), {'here': False, 'name': 'Plan.pdf', 'sha256': old_files._row(name).sha256})
        self.assertEqual(kept_files.open_file(self.link, OURS[0]), (None, 'in_archive'))
        self.assertEqual(old_files.old_files(later, '', 50), [])
        with self.assertRaises(Exception):
            old_files.put_back(name, iter([b'wrong']), sha, size)
        self.assertFalse(old_files.look(name)['here'])
        old_files.put_back(name, iter([content[:4], content[4:]]), sha, size)
        kept_files.open_file(self.link, OURS[0])[1].close()
        self.assertIsNone(old_files.look('gone'))
        self.assertTrue(old_files.may_open(name, OURS[0]))
        self.assertFalse(old_files.may_open(name, OURS[1]), 'has not come with the link yet')
        self.assertFalse(old_files.may_open(name, CUSTOMER))

    def test_nobody_changes_or_deletes_around_the_steps(self):
        class Record(types.SimpleNamespace):
            def is_new(self):
                return self.new
        for doctype in TYPES:
            plain = Record(doctype=doctype, flags={}, new=True)
            for guard in (guards.request_write, guards.request_keep):
                with self.assertRaises(fake.PermissionError):
                    guard(plain)
            guards.request_write(Record(doctype=doctype, flags={'file_requests_service': True}, new=True))
            guards.request_keep(Record(doctype=doctype, flags={'file_requests_over': True}, new=False))
        with self.assertRaises(fake.PermissionError):
            guards.request_write(Record(doctype=asks.EVENT, flags={'file_requests_service': True}, new=False))


# ---------- the mailbox ----------

class MailServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, content):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(content if isinstance(content, bytes) else json.dumps(content).encode())

        def do_GET(self):
            self.server.auth.add(self.headers['Authorization'])
            if self.path == '/jmap/session':
                return self.answer({'primaryAccounts': {intake.MAIL: 'acc'}, 'downloadUrl':
                                    'https://mail.public.example/jmap/download/{accountId}/{blobId}/{name}?accept={type}'})
            blob = re.fullmatch(r'/jmap/download/acc/b(\d+)/mail\.eml\?accept=message%2Frfc822', self.path)[1]
            if int(blob) in getattr(self.server, 'broken', ()):
                return self.send_error(500)
            return self.answer(self.server.mails[int(blob)][0])

        def do_POST(self):
            method, args, _ = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['methodCalls'][0]
            mails = self.server.mails
            assert args['accountId'] == 'acc'
            if method == 'Email/query':
                result = {'ids': [str(i) for i in sorted(mails)][args['position']:][:args['limit']]}
            elif method == 'Email/get':
                result = {'list': [{'id': i, 'blobId': 'b' + i, 'size': len(mails[int(i)][0]), 'receivedAt': mails[int(i)][1]}
                                   for i in reversed(args['ids'])]}
            else:
                assert method == 'Email/set' and set(args) == {'accountId', 'destroy'}
                for i in args['destroy']:
                    del mails[int(i)]
                result = {'destroyed': args['destroy']}
            self.answer({'methodResponses': [[method, result, 'a']]})


class Mailbox(Case):
    def setUp(self):
        super().setUp()
        self.server = MailServer(('127.0.0.1', 0), MailServer.Handler)
        self.server.mails, self.server.auth, self.number = {}, set(), 0
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.login = {'login': 'intake@example.com', 'secret': 'not-a-real-one', 'tier': 'production'}
        Path(folder, 'login').write_text(json.dumps(self.login))
        Path(folder, 'key').write_text(KEY + '\n')
        fake.conf['cloud_file_requests'] = {'jmap_url': f'http://127.0.0.1:{self.server.server_address[1]}',
                                            'mailbox_file': os.path.join(folder, 'login'),
                                            'slip_key_file': os.path.join(folder, 'key')}
        self.addCleanup(fake.conf.pop, 'cloud_file_requests', None)
        lock = types.ModuleType('frappe.utils.synchronization')
        from contextlib import nullcontext
        lock.filelock = lambda name, timeout=0: nullcontext()
        patch = mock.patch.dict(sys.modules, {'frappe.utils.synchronization': lock})
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, raw, age=0):
        self.number += 1
        at = datetime.now(timezone.utc) - timedelta(minutes=age)
        self.server.mails[self.number] = (raw, at.strftime('%Y-%m-%dT%H:%M:%SZ'))

    def test_a_mail_and_its_slip_are_handled_and_destroyed(self):
        self.put(raw_slip(sender=OURS[0], to=(SENDER,), user=OURS[0], ident='out@example.com'))
        intake.poll()
        self.put(raw_mail())
        self.put(raw_slip())
        intake.poll()
        self.assertEqual(self.server.mails, {})
        self.assertEqual([m['recipients'] for m in MAILS], [[SENDER]])
        self.assertEqual(len(self.server.auth), 1)

    def test_a_copy_waits_for_its_slip_and_without_one_counts_for_nothing(self):
        know()
        self.put(raw_mail())
        intake.poll()
        self.assertEqual((len(self.server.mails), MAILS), (1, []))
        self.put(raw_slip(script_key='z' * 43))
        intake.poll()
        self.assertEqual(MAILS, [], 'a slip somebody else wrote')
        self.put(raw_slip())
        intake.poll()
        self.assertEqual((self.server.mails, len(MAILS)), ({}, 1))
        self.put(raw_mail(ident='late@x.example', text='https://we.tl/late'), age=20)
        intake.poll()
        self.assertEqual((self.server.mails, len(MAILS)), ({}, 1))

    def test_a_slip_of_another_mail_does_not_help(self):
        know()
        self.put(raw_mail())
        self.put(raw_slip(ident='other@supplier.example'))
        self.put(raw_slip(sender='boss@supplier.example'))
        intake.poll()
        self.assertEqual(MAILS, [])

    def test_a_forged_twin_beside_the_true_mail_makes_it_unchecked(self):
        know()
        self.put(raw_mail())
        self.put(raw_slip())
        self.put(raw_mail())
        self.put(raw_slip(dmarc='fail'))
        intake.poll()
        self.assertEqual(MAILS, [])

    def test_one_bad_mail_does_not_stop_the_others(self):
        know()
        self.put(raw_mail(ident='bad@x.example', text='https://we.tl/bad'))
        self.put(raw_slip(ident='bad@x.example'))
        self.put(raw_mail())
        self.put(raw_slip())
        real = file_requests.arrived

        def arrived(mail, *more):
            if mail.id.startswith('bad'):
                raise RuntimeError('broken')
            return real(mail, *more)
        with mock.patch.object(file_requests, 'arrived', arrived):
            intake.poll()
        self.assertEqual((len(self.server.mails), len(MAILS)), (2, 1), 'the bad one is tried again')
        intake.poll()
        self.assertEqual((self.server.mails, len(MAILS)), ({}, 2))

    def test_mails_nobody_can_read_do_not_stop_the_others(self):
        know()
        plain = b'From: %s\r\nTo: ravi@example.com\r\nMessage-ID: <%d@odd.example>\r\n%s\r\n\r\nHere: https://we.tl/%d\r\n'
        odd = [b'Content-Type: text/plain; charset=undefined', b'Content-Type: text/plain; charset=idna',
               b'Content-Type: text/plain; charset="a\x00b"', b'Subject: =?undefined?B?eA==?=', b'Subject: =?utf-8?B?x?=',
               b"Content-Type: text/plain; name*=idna''%FF%FF.x", b'Content-Type: multipart/mixed; boundary="\x00"']
        for number, line in enumerate(odd):
            self.put(plain % (SENDER.encode(), number, line, number))
        parts = b''.join(b'Content-Type: multipart/mixed; boundary=b%d\r\n\r\n--b%d\r\n' % (n, n) for n in range(1200))
        self.put(b'From: x@y.example\r\nMessage-ID: <deep@y.example>\r\n' + parts + b'\r\nx')
        self.put(raw_mail())
        self.put(raw_slip())
        intake.poll()
        self.assertEqual([m['recipients'] for m in MAILS], [[SENDER]], 'the good mail was handled')
        left = [raw for raw, _ in self.server.mails.values()]
        self.assertFalse(any(b'deep@' in raw for raw in left), 'the same bytes fail every time: it goes at once')
        self.assertTrue(any('could not be read or handled' in str(entry) for entry in base.LOGGED))

    def test_a_slip_that_cannot_be_noted_does_not_stop_the_others(self):
        for n in range(3):
            self.put(raw_slip(sender=OURS[0], to=(f'p{n}@x.example',), user=OURS[0], ident=f'{n}@example.com'))
        real = file_requests.written

        def written(slip):
            if slip.id.startswith('1'):
                raise RuntimeError('broken')
            real(slip)
        with mock.patch.object(file_requests, 'written', written):
            intake.poll()
        self.assertEqual((list(self.server.mails), len(base.TABLES[asks.WRITTEN])), ([2], 2))
        intake.poll()
        self.assertEqual((self.server.mails, len(base.TABLES[asks.WRITTEN])), ({}, 3))

    def test_a_mail_whose_file_finds_no_room_is_never_dropped(self):
        know()
        self.put(raw_mail(), 60 * 24 * 40)
        self.put(raw_slip(), 60 * 24 * 40)
        with mock.patch.object(file_requests, 'arrived', lambda *a: False):
            intake.poll()
            intake.poll()
        self.assertEqual(len(self.server.mails), 2)
        intake.poll()
        self.assertEqual((self.server.mails, len(MAILS)), ({}, 1))

    def test_a_mail_and_its_slip_in_two_batches_belong_together(self):
        know()
        self.put(raw_mail(ident='alone@x.example'), 60 * 24 * 3)
        self.put(raw_mail(), 60 * 24 * 3)
        self.put(raw_slip(), 60 * 24 * 3)
        for n in range(3):
            self.put(raw_slip(sender=OURS[0], to=(f'p{n}@x.example',), user=OURS[0], ident=f'{n}@example.com'))
        with mock.patch.object(intake, 'BATCH', 2):
            with mock.patch.object(file_requests, 'arrived', lambda *a: False):
                intake.poll()
                intake.poll()
            self.assertEqual(list(self.server.mails), [2, 3], 'held for its file, both stay')
            intake.poll()
        self.assertEqual((self.server.mails, len(MAILS)), ({}, 1))

    def test_a_mail_the_server_does_not_hand_over_is_dropped_after_a_day(self):
        know()
        self.put(raw_mail(ident='gone@x.example'))
        self.put(raw_mail())
        self.put(raw_slip())
        self.server.broken = {1}
        intake.poll()
        self.assertEqual((list(self.server.mails), len(MAILS)), ([1], 1))
        self.server.mails[1] = (self.server.mails[1][0], '2020-01-01T00:00:00Z')
        base.LOGGED.clear()
        intake.poll()
        self.assertEqual((self.server.mails, len(base.LOGGED)), ({}, 1))

    def test_with_the_switch_off_the_mailbox_is_emptied_unread(self):
        fake.conf['cloud_features']['file_requests'] = False
        for n in range(5):
            self.put(raw_mail(ident=f'{n}@x.example'))
        with mock.patch.object(intake, 'BATCH', 2), mock.patch.object(intake.Mailbox, 'raw', side_effect=AssertionError):
            intake.poll()
        self.assertEqual((self.server.mails, MAILS, base.TABLES[asks.DOCTYPE]), ({}, [], {}))

    def test_a_test_copy_never_touches_production_s_mailbox_nor_the_other_way_round(self):
        for copy, tier, works in ((True, 'production', False), (True, None, False), (False, 'test', False),
                                  (False, None, False), (True, 'test', True), (False, 'production', True)):
            self.login['tier'] = tier
            Path(fake.conf['cloud_file_requests']['mailbox_file']).write_text(json.dumps(self.login))
            fake.conf['cloud_test_copy'] = copy
            for switch in (True, False):
                fake.conf['cloud_features']['file_requests'] = switch
                self.server.auth.clear()
                self.put(raw_slip(sender=OURS[0], to=(SENDER,), user=OURS[0]))
                intake.poll()
                self.assertEqual((bool(self.server.auth), bool(self.server.mails)), (works, not works), (copy, tier, switch))
                self.server.mails.clear()

    def test_a_mailbox_that_is_not_emptied_raises_an_alert_and_ends_it(self):
        told = []
        api = types.ModuleType('erpnext_drive_integrations.admin_alerts.api')
        api.enabled = lambda: True
        api.validate = lambda body: body
        api.upsert = lambda source, alert: told.append((source, alert['key'], alert['state']))
        good = fake.conf['cloud_file_requests']['jmap_url']
        now = [1000]
        with mock.patch.dict(sys.modules, {api.__name__: api}), mock.patch.object(intake.time, 'time', lambda: now[0]):
            fake.conf['cloud_file_requests']['jmap_url'] = 'http://127.0.0.1:1'
            intake.poll()
            self.assertEqual(told, [], 'one failure is nothing')
            now[0] += 1801
            intake.poll()
            intake.poll()
            fake.conf['cloud_file_requests']['jmap_url'] = good
            intake.poll()
            intake.poll()
        self.assertEqual(told, [('file_links', 'file-requests-mailbox', 'open'), ('file_links', 'file-requests-mailbox', 'resolved')])

    def test_a_long_queue(self):
        with mock.patch.object(intake, 'BATCH', 3):
            for n in range(5):
                self.put(raw_slip(sender=OURS[0], to=(f'p{n}@x.example',), user=OURS[0], ident=f'{n}@example.com'))
            intake.poll()
        self.assertEqual((self.server.mails, len(base.TABLES[asks.WRITTEN])), ({}, 5))

    def test_a_mail_server_that_is_down_is_logged_without_an_address(self):
        fake.conf['cloud_file_requests']['jmap_url'] = 'http://127.0.0.1:1'
        base.LOGGED.clear()
        intake.poll()
        self.assertEqual(len(base.LOGGED), 1)
        self.assertNotIn('127.0.0.1', str(base.LOGGED))


class Off(Case):
    feature = False

    def test_nothing_works_while_the_switch_is_off(self):
        self.assertEqual(request_public.open_link('x' * 43)['code'], 'not_available')
        self.assertEqual(request_public.confirm('x' * 43, '1')['code'], 'not_available')
        self.assertEqual(file_requests.part('x' * 43, 'x' * 43, '0', b'x')['code'], 'not_available')
        self.assertEqual(file_requests.finish('x' * 43, 'x' * 43, 'a', '1')['code'], 'not_available')
        self.assertEqual(file_requests.decline('x' * 43, 'x' * 43)['code'], 'not_available')
        self.assertEqual(file_requests.news(), {'ok': False, 'code': 'not_available'})
        for call in (file_requests.state, file_requests.ask, file_requests.seen):
            with self.assertRaises(fake.PermissionError):
                call('a@b.example')
        with mock.patch.object(intake, 'Mailbox', side_effect=AssertionError):
            file_requests.every_minute()
        file_requests.sweep()


# ---------- the parts together ----------

def scope_of_hooks():
    scope = {}
    exec((APP / 'file_links/hooks.py').read_text(encoding='utf-8'), scope)
    return scope


class Redirected(Exception):
    pass


class Wiring(unittest.TestCase):
    def test_only_the_page_and_its_five_calls_pass_the_sign_in_gateway(self):
        import yaml
        http_ = yaml.safe_load((ROOT / 'deployment/config/proxy/cloud-native-clients.yaml').read_text(encoding='utf-8'))['http']
        mine = {' '.join(r['rule'].split()): r for n, r in http_['routers'].items() if 'file-request' in n}
        call = '/api/method/erpnext_drive_integrations.file_links.request_public.'
        expect = [('/file-request', 'GET')] + [(call + n, 'POST') for n in ('open_link', 'confirm', 'part', 'finish', 'decline')]
        self.assertEqual(sorted(mine), sorted(f'Host(`erp.example.com`) && Path(`{p}`) && Method(`{m}`)' for p, m in expect))
        for router in mine.values():
            self.assertEqual(router['middlewares'], ['cloud-native-clean-headers'])
        source = (APP / 'file_links/request_public.py').read_text(encoding='utf-8')
        self.assertEqual(source.count('@frappe.whitelist('), source.count("allow_guest=True, methods=['POST']"))
        for name in ('file_requests', 'kept_files', 'intake', 'old_files'):
            self.assertNotIn('allow_guest', (APP / f'file_links/{name}.py').read_text(encoding='utf-8'))

    def test_the_upload_page(self):
        page = (APP / 'www/file_request.html').read_text(encoding='utf-8')
        for text in ('We sent a code to your mail address. Enter it here.', 'This code is not right. Try again.',
                     'Choose the file to send to ', 'Your file was sent. You can close this page.',
                     'This file is too big. The limit is ', 'We do not accept this kind of file.', 'This link has ended.',
                     'Please write to ', '>Continue<', '>Choose file<', '>I will not send it<', '"Thank you. We will tell "',
                     'We could not send the code now. Try again in a few minutes.', 'Something went wrong. Try again in a few minutes.',
                     'Too many requests. Try again later.', 'Choose another file', 'width=device-width',
                     'credentials: "omit"', 'no-referrer', 'location.hash'):
            self.assertIn(text, page)
        for text in ('{{', '{%', 'innerHTML', 'src=', 'http://', 'https://', 'localStorage', 'location.search'):
            self.assertNotIn(text, page)
        self.assertEqual(asks.PAGE_PATH, '/file-request')

    def test_no_step_fetches_a_link(self):
        for name in ('file_requests', 'request_rules', 'request_mail', 'incoming', 'kept_files'):
            source = (APP / f'file_links/{name}.py').read_text(encoding='utf-8')
            for word in ('urlopen', 'import requests', 'make_get_request', 'http.client'):
                self.assertNotIn(word, source, name)

    def test_the_records_and_the_settings(self):
        def record(name):
            return json.loads((APP / f'file_links/doctype/{name}/{name}.json').read_text(encoding='utf-8'))
        for name in ('file_request', 'file_request_event', 'kept_mail_file', 'mail_written_to'):
            data = record(name)
            self.assertIn(data['name'], TYPES)
            self.assertEqual(data['field_order'], [f['fieldname'] for f in data['fields']])
            self.assertEqual(data['permissions'], [{'role': 'System Manager', 'read': 1, 'report': 1}])
            self.assertTrue(all(f['read_only'] for f in data['fields']))
        fields = {f['fieldname']: f for f in record('file_link_settings')['fields']}
        for key, default, low, high in (('file_request_auto_per_day', 3, 0, 20), ('file_request_max_mb', 100, 1, 500),
                                        ('file_request_days', 7, 1, 30), ('file_request_reminders', 2, 0, 2),
                                        ('file_request_reminder_hours', 24, 12, 168),
                                        ('file_request_waiting_max_mb', 5000, 500, 100000)):
            spec = rules.SETTING[key]
            self.assertEqual((spec['default'], spec['low'], spec['high'], fields[key]['default']),
                             (default, low, high, str(default)))
        events = {f['fieldname']: f for f in record('file_request_event')['fields']}
        self.assertEqual(events['kind']['options'].split('\n'), list(asks.KINDS))
        states = {f['fieldname']: f for f in record('file_request')['fields']}['state']
        self.assertEqual(states['options'].split('\n'), list(asks.STATES))
        # Every field a step writes exists.
        known = {f['fieldname'] for f in record('file_request')['fields']}
        written = set(re.findall(r"\bdoc\.([a-z_]+)(?:, doc\.[a-z_]+)* =", (APP / 'file_links/file_requests.py').read_text()))
        self.assertLessEqual(written - {'last_at'}, known)

    def test_the_guide_names_every_setting_code_and_reason(self):
        guide = (ROOT / 'docs/guides/file-requests.md').read_text(encoding='utf-8')
        for word in (*asks.REFUSALS, *asks.REASONS, 'file_request_auto_per_day', 'file_request_max_mb', 'file_request_days',
                     'file_request_reminders', 'file_request_reminder_hours', 'file_request_waiting_max_mb',
                     'keep_days', 'jmap_url', 'mailbox_file', 'slip_key_file'):
            self.assertIn(f'`{word}`', guide, word)

    def test_the_jobs_and_the_addresses(self):
        source = (APP / 'file_links/hooks.py').read_text(encoding='utf-8')
        scope = {}
        exec(source, scope)
        taken = next(ast.literal_eval(node.value) for node in ast.parse((APP / 'hooks.py').read_text(encoding='utf-8')).body
                     if isinstance(node, ast.Assign) and node.targets[0].id == '_list_hooks')
        self.assertIn('page_renderer', taken, 'the main hooks take it over')
        self.assertIn('erpnext_drive_integrations.file_links.file_requests.sweep', scope['scheduler_events']['hourly'])
        self.assertEqual(scope['scheduler_events']['cron'],
                         {'* * * * *': [f'erpnext_drive_integrations.file_links.{name}.every_minute'
                                        for name in ('file_requests', 'sent_files', 'mail_sending')],
                          '*/5 * * * *': ['erpnext_drive_integrations.file_links.erp_queue.look']})
        self.assertIn({'from_route': '/received-file', 'to_route': 'received_file'}, scope['website_route_rules'])


if __name__ == '__main__':
    unittest.main()
