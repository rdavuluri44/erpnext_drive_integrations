"""P182: the ERP's own mails carry links, not files, on the real Frappe, Frappe HR and MariaDB, through Frappe's own mail queue to a mail server that
listens here.

Set aside in this process: Drive is a dictionary that can be "down", and the PDF maker writes the page's text and can "break". Made-up people only.
Run by trial.py as a process of its own, with the switches of the feature on in the site's config, and put back after.
"""
import base64
import json
import re
import socketserver
import subprocess
import sys
import threading
import traceback
from email import message_from_bytes, policy
from pathlib import Path

from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

SITE = 'new.localhost'
CONFIG = Path('/bench/sites') / SITE / 'site_config.json'
CLERK, MATE, STAFF, HR = (f'erp.{name}@example.com' for name in ('clerk', 'mate', 'staff', 'hr'))
WITHOUT = 'erp.without@home.example'        # an employee without an account
STORES = 'erp.stores@example.com'           # a shared mailbox of ours, nobody's account
ANNA, BEN = 'anna@customer.example', 'ben@supplier.example'
ERP_LOGIN = 'erp.robot@example.com'
BOM = b'\xef\xbb\xbfterms;\xe2\x82\xb9 500\r\n'
SENT, REFUSE, DRIVE, DOWN, BROKEN, DONE = [], [False], {}, [False], [False], []


class Listener(socketserver.StreamRequestHandler):
    """As much of a mail server as Frappe needs."""

    def handle(self):
        say = lambda text: self.wfile.write(text.encode() + b'\r\n')  # noqa: E731
        say('220 here')
        people = []
        while line := self.rfile.readline():
            word = line.strip().upper()
            if word.startswith(b'EHLO'):
                say('250-here'), say('250 SIZE 50000000')
            elif word.startswith(b'MAIL'):
                people = []
                say('250 ok')
            elif word.startswith(b'RCPT'):
                people.append(re.search(rb'<([^>]*)>', line).group(1).decode())
                say('250 ok')
            elif word == b'DATA':
                say('354 go on')
                data = b''
                while (line := self.rfile.readline()) != b'.\r\n':
                    data += line[1:] if line.startswith(b'..') else line
                if REFUSE[0]:
                    say('451 later')
                else:
                    SENT.append((people, message_from_bytes(data, policy=policy.default), data))
                    say('250 ok')
            elif word == b'QUIT':
                say('221 bye')
                return
            else:
                say('250 ok')


def check(what, good, seen=''):
    DONE.append([f'mails of the ERP: {what}', bool(good), str(seen)[:600]])


def files_of(mail):
    return [(part.get_filename(), part.get_payload(decode=True)) for part in mail.walk()
            if not part.is_multipart() and (part.get_content_maintype() != 'text' or part.get_content_disposition() == 'attachment')]


def text_of(mail, kind='html'):
    return mail.get_body((kind,)).get_content()


def token(mail):
    return re.search(r'/(file-link#|received-file\?id=)([A-Za-z0-9_-]{43})', text_of(mail)).group(2)


def run():
    import frappe
    from frappe.utils import add_to_date, now_datetime
    frappe.init(site=SITE)
    frappe.connect()
    from frappe.core.doctype.communication.communication import Communication

    from erpnext_drive_integrations.custom_hr import access
    from erpnext_drive_integrations.drive_store import drive
    from erpnext_drive_integrations.file_links import (cards, drive_files, drive_history, erp_mail, erp_mail_rules, erp_queue, erp_senders, mail_boxes, mail_server,
                                                       rules, service, times)

    def put(space_id, path, content, content_type=None):
        if DOWN[0]:
            raise drive.DriveError('Drive could not be reached (ConnectionError).')
        DRIVE[(space_id, path)] = content
        return f'{space_id}!{len(DRIVE)}'

    def resolve(space_id, path):
        content = DRIVE[(space_id, path)]
        return {'space_id': space_id, 'path': path, 'name': path.rsplit('/', 1)[-1], 'file_id': '1', 'size': len(content), 'etag': '1', 'checksum': '',
                'modified': '', 'type': ''}
    drive.create_space = lambda *a: 'erp$records'
    drive.ensure_folders = lambda *a: None
    drive.put_file = put
    drive_files.resolve = resolve
    drive_files.stream = lambda space_id, path, limit_bytes=None: iter([DRIVE[(space_id, path)]])
    drive_history.by_id = lambda file_id: {'size': 1}
    # Who has which mailbox: each their own, and MATE is in the shared one.
    there = [{'id': name, 'name': name, 'emailAddress': name, 'domainId': 'd', 'createdAt': '2026-01-01T00:00:00Z', 'memberGroupIds': {STORES: name == MATE}}
             for name in (CLERK, MATE, STAFF, HR, STORES)]
    there[1]['aliases'] = [{'name': 'old.mate', 'domainId': 'd'}]
    AWAY = [False]

    def directory(*a, **k):
        if AWAY[0]:
            raise mail_boxes.Unknown
        return mail_boxes.Directory(there, [], [{'id': 'd', 'name': 'example.com'}])
    mail_boxes.directory = directory
    mail_boxes.login_of = lambda user: user
    import frappe.utils.pdf as pdf

    def made(html):
        if BROKEN[0]:
            raise OSError('the PDF maker is gone')
        return b'%PDF ' + re.sub('<[^>]+>', ' ', html).encode()
    pdf.get_pdf = lambda html, *a, **k: made(html)
    pdf.get_chrome_pdf = lambda print_format, html, *a, **k: made(html)

    def at_once(method, *a, **k):
        from inspect import signature
        frappe.get_attr(method)(**k) if isinstance(method, str) else method(**{n: v for n, v in k.items() if n in signature(method).parameters})
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Listener)
    server.daemon_threads = True     # Frappe keeps its connection open
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # ---------- the people and the records ----------
    def row(doctype, name, **values):
        doc = frappe.get_doc({'doctype': doctype, **values})
        doc.name = name
        doc.db_insert()
    for user in (CLERK, MATE, STAFF, HR):
        if not frappe.db.exists('User', user):
            frappe.get_doc({'doctype': 'User', 'email': user, 'first_name': user.split('@')[0], 'send_welcome_email': 0, 'user_type': 'System User',
                            'roles': [{'role': 'Purchase User'}]}).insert(ignore_permissions=True)
    row('Employee', 'ERP-EMP-1', employee_name='Staff', first_name='Staff', status='Active', user_id=STAFF, prefered_email=STAFF, company_email=STAFF)
    row('Employee', 'ERP-EMP-2', employee_name='Without', first_name='Without', status='Active', personal_email=WITHOUT, prefered_email=WITHOUT)
    for number, employee in (('1', 'ERP-EMP-1'), ('2', 'ERP-EMP-2')):
        row('Salary Slip', f'ERP-SLIP-{number}', employee=employee, employee_name='x', docstatus=1, start_date='2026-11-01', end_date='2026-11-30',
            posting_date='2026-11-30', net_pay=98765)
    row('ToDo', 'ERP-TODO', description='The order', status='Open', owner=CLERK, allocated_to=CLERK)
    for key, value in {'company_mail_domains': 'example.com', 'legal_reasons': 'Notice under the contract', 'erp_mail_waiting_alert_minutes': 10}.items():
        frappe.db.set_single_value('File Link Settings', key, value)
    frappe.db.set_value('Email Account', {'default_outgoing': 1}, 'default_outgoing', 0)
    row('Email Account', 'ERP Robot', email_id=ERP_LOGIN, email_account_name='ERP Robot', enable_outgoing=1, default_outgoing=1, smtp_server='127.0.0.1',
        smtp_port=server.server_address[1], no_smtp_authentication=1, service='')
    frappe.db.commit()
    frappe.clear_cache()
    frappe.local.outgoing_email_account = {}

    # ---------- helpers ----------
    def queue(**filters):
        return frappe.get_all('Email Queue', filters=filters, fields=['name', 'status', 'send_after', 'message', 'attachments', 'error', 'owner'], order_by='creation asc')

    def new(call, user=CLERK):
        """The rows this call puts into the queue."""
        before = {r.name for r in queue()}
        frappe.set_user(user)
        try:
            call()
        finally:
            frappe.set_user('Administrator')
        frappe.db.commit()
        return [r for r in queue() if r.name not in before]

    def leave(rows):
        """Frappe's job sends them. Answers the mails that left, by recipient."""
        del SENT[:]
        for r in rows:
            frappe.db.set_value('Email Queue', r.name, 'send_after', None)
            frappe.get_doc('Email Queue', r.name).send()
        return {people[0]: mail for people, mail, _ in SENT}

    def state(rows):
        return [frappe.db.get_value('Email Queue', r.name, 'status') for r in rows]

    def opened(call):
        frappe.local.request = Request(EnvironBuilder(method='POST').get_environ())
        try:
            said = call()
        except Exception as error:  # noqa: BLE001 - a refusal is an answer here
            return f'{type(error).__name__}: {error}'
        finally:
            del frappe.local.request
        return said['file'].read() if said.get('ok') else said['code']

    def links():
        return frappe.db.count('File Link')

    def told(who, text, doctype='ToDo', name='ERP-TODO'):
        """Whether this person has the notice, and it leads to the record the mail was about."""
        return bool(frappe.db.exists('Notification Log', {'for_user': who, 'subject': f'{doctype} {name}: {text}', 'document_type': doctype, 'document_name': name}))

    def failed_long_ago(rows, days=8):
        frappe.db.sql("update `tabERP Mail` set failed_utc=%s where queue=%s", (add_to_date(times.utc_now(), days=-days), rows[0].name))
    todo = {'reference_doctype': 'ToDo', 'reference_name': 'ERP-TODO'}
    printed = {'print_format_attachment': 1, 'doctype': 'ToDo', 'name': 'ERP-TODO', 'print_letterhead': False}

    # ---------- the new code before `bench migrate` ----------
    frappe.db.set_single_value('System Settings', 'store_attached_pdf_document', 0)      # it reads the PDF, and ours here is none
    new_tables = ('ERP Mail', 'ERP Mail File')
    for kind in new_tables:
        frappe.db.sql_ddl(f'rename table `tab{kind}` to `away{kind}`')
    tables, frappe.db.table_exists = frappe.db.table_exists, lambda kind, cached=True: kind not in new_tables
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='No file', message='<p>No file</p>', **todo))
    check('before the migrate a mail without a file leaves', sorted(leave(rows)) == [ANNA], state(rows))
    rows = new(lambda: frappe.sendmail(recipients=['early@customer.example'], subject='Early', message='<p>Early</p>', attachments=[dict(printed)], **todo))
    check('before the migrate a mail with a file is taken and waits as it is', len(rows) == 1 and leave(rows) == {} and state(rows) == ['Not Sent']
          and not frappe.db.get_value('Email Queue', rows[0].name, 'send_after'), state(rows))
    frappe.conf['cloud_features']['erp_mail_links'] = False
    off = new(lambda: frappe.sendmail(recipients=[BEN], subject='Off', message='<p>Off</p>', attachments=[dict(printed)], **todo))
    mails = leave(off)
    check('before the migrate and switched off, the queue is Frappe\'s own', sorted(mails) == [BEN] and len(files_of(mails[BEN])) == 1, state(off))
    frappe.conf['cloud_features']['erp_mail_links'] = True
    frappe.db.table_exists = tables
    for kind in new_tables:
        frappe.db.sql_ddl(f'rename table `away{kind}` to `tab{kind}`')
    mails = leave(rows)
    check('after it, it leaves with its link', sorted(mails) == ['early@customer.example'] and not files_of(mails['early@customer.example'])
          and token(mails['early@customer.example']), state(rows))

    # ---------- one mail, several people ----------
    rows = new(lambda: frappe.sendmail(recipients=[ANNA, MATE, WITHOUT], cc=[STORES], bcc=[BEN], subject='Order', message='<p>Grüße, the order.</p>', **todo,
                                       attachments=[{'fname': 'Größe.pdf', 'fcontent': b'%PDF one'}, dict(printed)], expose_recipients='header'))
    check('five recipients have a mail of their own in the queue', len(rows) == 5, len(rows))
    check('no file stands in the queue', all(not erp_mail_rules.files_in(r.message, 300 * 1024) and r.attachments == '[]' for r in rows),
          [r.attachments for r in rows])
    mails = leave(rows)
    check('each gets one mail', sorted(mails) == sorted([ANNA, MATE, WITHOUT, STORES, BEN]) and len(SENT) == 5, (sorted(mails), state(rows)))
    check('no mail has a file', not [files_of(mail) for mail in mails.values() if files_of(mail)], [files_of(mail) for mail in mails.values()])
    check('each has its own links to both files', len({token(mail) for mail in mails.values()}) == 5
          and all(text_of(mail).count('Größe.pdf') == 1 and text_of(mail).count('ERP-TODO.pdf') == 1 for mail in mails.values()), text_of(mails[ANNA])[-1500:])
    check('also in the plain text', all('Größe.pdf' in text_of(mail, 'plain') and token(mail) in text_of(mail, 'plain') for mail in mails.values()))
    html = text_of(mails[ANNA])
    check('after the mail\'s own words and inside its page', html.index('Grüße, the order.') < html.index('data-file-links') < html.index('</body>'), html[-900:])
    check('the hidden recipient is named to nobody', not any(BEN in (mail['To'] or '') + (mail['Cc'] or '') for mail in mails.values()), mails[ANNA]['To'])
    check('our own people sign in, the others have the link page', {who: 'received-file' in text_of(mail) for who, mail in mails.items()} == {
        ANNA: False, BEN: False, WITHOUT: False, MATE: True, STORES: True})
    kept = json.dumps([[r.message, r.error] for r in queue()], default=str) + json.dumps(frappe.get_all('ERP Mail', fields=['*']), default=str)
    check('no secret of a link stands in the queue', not [who for who, mail in mails.items() if token(mail) in kept])
    check('the outsider has the file, in the first browser only', (opened(lambda: service.download(token(mails[ANNA]), None, 'b' * 43)),
          opened(lambda: service.download(token(mails[ANNA]), None, 'c' * 43))) == (b'%PDF one', 'code_needed'))
    check('the employee without an account needs a code', opened(lambda: service.download(token(mails[WITHOUT]), None, 'b' * 43)) == 'code_needed')
    own = token(mails[MATE])
    seen = {who: opened(lambda: service.open_company(own, who)) for who in (MATE, CLERK, STAFF, HR)}
    check('the colleague and the sender open it, others do not', seen == {MATE: b'%PDF one', CLERK: b'%PDF one', STAFF: 'no_access', HR: 'no_access'}, seen)
    seen = {who: opened(lambda: service.open_company(token(mails[STORES]), who)) for who in (MATE, STAFF, HR)}
    check('of a shared mailbox, who has it opens it', seen == {MATE: b'%PDF one', STAFF: 'no_access', HR: 'no_access'}, seen)
    check('sent again it does not leave twice', leave(rows) == {} and state(rows) == ['Sent'] * 5, state(rows))
    frappe.set_user(CLERK)
    mine = [link for link in service.mine()['links'] if link['recipient_email'] == ANNA]
    check('the sender sees the links without their address and can withdraw them', len(mine) == 2 and not any('address' in link for link in mine), mine)
    service.revoke(mine[0]['link']), service.revoke(mine[1]['link'])
    frappe.set_user('Administrator')
    check('withdrawn, it opens no more', opened(lambda: service.download(token(mails[ANNA]), None, 'b' * 43)) == 'link_revoked')

    kept, account = [], type(frappe.get_doc('Email Account', 'ERP Robot'))
    upstream = next(cls for cls in account.__mro__ if cls.__name__ == 'EmailAccount')
    was, upstream.append_email_to_sent_folder = upstream.append_email_to_sent_folder, lambda self, message: kept.append(message)
    frappe.db.set_value('Email Account', 'ERP Robot', 'append_emails_to_sent_folder', 1)
    frappe.clear_document_cache('Email Account', 'ERP Robot')
    frappe.db.set_single_value('File Link Settings', 'erp_mail_links_per_person_day', 1)
    rows = new(lambda: frappe.sendmail(recipients=[ANNA, BEN], subject='Two', message='<p>Two</p>', attachments=[
        {'fname': 'a.pdf', 'fcontent': b'%PDF a'}, {'fname': 'b.pdf', 'fcontent': b'%PDF b'}], **todo))
    check('a mail that was accepted is not stopped by the limit of a day', sorted(leave(rows)) == [ANNA, BEN], state(rows))
    check('the ERP\'s own Sent folder gets no recipient\'s links', kept == [], len(kept))
    leave(new(lambda: frappe.sendmail(recipients=[ANNA], subject='Plain', message='<p>Plain</p>', **todo)))
    check('a mail without a file is put there as before', len(kept) == 1, len(kept))
    frappe.db.set_single_value('File Link Settings', 'erp_mail_links_per_person_day', 500)
    frappe.db.set_value('Email Account', 'ERP Robot', 'append_emails_to_sent_folder', 0)
    frappe.clear_document_cache('Email Account', 'ERP Robot')
    upstream.append_email_to_sent_folder = was
    offer = b'Subject: The offer\r\nContent-Type: text/plain\r\n\r\nTheir own words\r\n'
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Mail', message='<p>Mail</p>', attachments=[{'fname': 'offer.eml', 'fcontent': offer}], **todo))
    mails = leave(rows)
    check('an attached mail is one file and one link', 'offer.eml' in text_of(mails[ANNA]) and not files_of(mails[ANNA]) and b'Their own words' not in SENT[0][2]
          and opened(lambda: service.download(token(mails[ANNA]), None, 'b' * 43)).replace(b'\r\n', b'\n') == offer.replace(b'\r\n', b'\n'))

    # ---------- Drive, the PDF maker and the mail server fail ----------
    for what, broken in (('Drive is down', DOWN), ('the PDF cannot be made', BROKEN)):
        rows = new(lambda: frappe.sendmail(recipients=[ANNA, BEN], subject='Wait', message='<p>Wait</p>', attachments=[dict(printed)], **todo))
        broken[0], before = True, links()
        check(f'{what}: nothing leaves', leave(rows) == {} and state(rows) == ['Not Sent'] * 2 and links() == before, state(rows))
        later = [frappe.db.get_value('Email Queue', r.name, 'send_after') for r in rows]
        check(f'{what}: it tries again later', all(at and at > now_datetime() for at in later), later)
        alerts = {'alert_key': 'file_links:erp-mail-waiting', 'status': 'Open'}
        erp_queue.look()
        check(f'{what}: not told at once', not frappe.db.exists('System Alert', alerts))
        frappe.db.sql("update `tabERP Mail` set failed_utc=%s where problem is not null", add_to_date(times.utc_now(), minutes=-11))
        erp_queue.look()
        check(f'{what}: told after the set time', frappe.db.exists('System Alert', alerts))
        broken[0] = False
        mails = leave(rows)
        check(f'{what}: then each leaves once, with its link', sorted(mails) == [ANNA, BEN] and not any(files_of(m) for m in mails.values())
              and len({token(m) for m in mails.values()}) == 2 and links() == before + 2, (sorted(mails), state(rows)))
        erp_queue.look()
        check(f'{what}: and the alert is closed', not frappe.db.exists('System Alert', alerts))
    rows, before = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Later', message='<p>Later</p>', attachments=[{'fname': 'a.pdf', 'fcontent': b'%PDF a'}], **todo)), links()
    REFUSE[0] = True
    try:
        leave(rows)
    except Exception:  # noqa: BLE001 - Frappe's job writes it down and goes on
        frappe.db.rollback()
    check('the mail server says later: it stays in the queue', state(rows) == ['Not Sent'], state(rows))
    # Frappe's own job, on a server that writes the local variables of an error down.
    from frappe.email import queue as frappe_queue
    seed = frappe.db.get_value('File Link', {'erp_mail': frappe.db.get_value('ERP Mail', {'queue': rows[0].name}, 'name')}, 'token_seed')
    secret = rules.token(service.secret(), seed)
    get_queue, logged = frappe_queue.get_queue, set(frappe.get_all('Error Log', pluck='name'))
    frappe_queue.get_queue, developer, frappe.conf.developer_mode = lambda: [frappe._dict(name=rows[0].name)], frappe.conf.developer_mode, 1
    frappe_queue.flush()
    frappe_queue.get_queue, frappe.conf.developer_mode, REFUSE[0] = get_queue, developer, False
    logged = [r for r in frappe.get_all('Error Log', fields=['name', 'method', 'error']) if r.name not in logged]
    texts = json.dumps(logged, default=str) + str(frappe.db.get_value('Email Queue', rows[0].name, 'error'))
    check('the Error Log hears of it, and has neither the link nor the mail', logged and not [word for word in (secret, '<p>Later', 'Subject: Later') if word in texts], texts)
    check('and leaves with the same link', sorted(leave(rows)) == [ANNA] and links() == before + 1, (state(rows), links() - before))

    rows, BROKEN[0] = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Never', message='<p>Never</p>', attachments=[dict(printed)], **todo)), True
    leave(rows)
    failed_long_ago(rows)
    leave(rows)
    check('what never works is given up after the set days, and its sender is told', state(rows) == ['Error']
          and frappe.db.get_value('Email Queue', rows[0].name, 'error') == 'A file of this mail could not be prepared.'
          and told(CLERK, 'A file of this mail could not be prepared.'), state(rows))
    row('ToDo', 'ERP-ROBOT', description='Written by the ERP', status='Open', owner=CLERK, allocated_to=CLERK)
    frappe.get_doc('User', HR).add_roles('System Manager')
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Robot', message='<p>Robot</p>', attachments=[dict(printed)],
                                       reference_doctype='ToDo', reference_name='ERP-ROBOT'), 'Administrator')
    leave(rows)
    failed_long_ago(rows)
    leave(rows)
    BROKEN[0] = False
    frappe.get_doc('User', HR).remove_roles('System Manager')
    check('of a mail the ERP itself wrote the administrators are told', state(rows) == ['Error']
          and told(HR, 'A file of this mail could not be prepared.', name='ERP-ROBOT'), state(rows))

    # Its files cannot even be taken out: nothing is kept beside it, only the queue knows it.
    frappe.conf['cloud_features']['erp_mail_links'] = False
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Bare', message='<p>Bare</p>', attachments=[dict(printed)], **todo))
    frappe.conf['cloud_features']['erp_mail_links'] = True
    take, erp_queue.take = erp_queue.take, lambda doc: 1 / 0
    first = leave(rows) == {} and state(rows) == ['Not Sent']
    alerts = {'alert_key': 'file_links:erp-mail-waiting', 'status': 'Open'}
    frappe.db.set_value('Email Queue', rows[0].name, 'creation', add_to_date(now_datetime(), days=-20), update_modified=False)
    frappe.db.commit()
    leave(rows)
    check('a mail that was old when it was taken over is not given up at its second failure', state(rows) == ['Not Sent'], state(rows))

    def tried_first(**ago):
        frappe.db.set_value('Email Queue', rows[0].name, 'error', erp_mail_rules.waits(add_to_date(times.utc_now(), **ago)))
        frappe.db.commit()      # a failure undoes what is not stored yet
    tried_first(minutes=-11)
    erp_queue.look()
    check('a mail whose files cannot be taken out waits, and is told after the set time', first and frappe.db.exists('System Alert', alerts), state(rows))
    tried_first(days=-8)
    leave(rows)
    erp_queue.take = take
    erp_queue.look()
    check('and is given up after the set days', state(rows) == ['Error'] and not frappe.db.exists('System Alert', alerts)
          and frappe.db.exists('System Alert', {'alert_key': 'file_links:erp-mail-refused', 'status': 'Open'}), state(rows))

    # Switched off while mails wait: no failure of theirs, and the administrators hear of it.
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Switch', message='<p>Switch</p>', attachments=[{'fname': 'a.pdf', 'fcontent': b'%PDF a'}], **todo))
    failed_long_ago(rows)
    frappe.conf['cloud_features']['erp_mail_links'] = False
    left = leave(rows)
    check('switched off, a waiting mail stays and its days do not run', left == {} and state(rows) == ['Not Sent']
          and frappe.db.get_value('ERP Mail', {'queue': rows[0].name}, ['problem', 'failed_utc']) == ('not_available', None), state(rows))
    erp_queue.look()
    early = frappe.db.exists('System Alert', alerts)
    frappe.db.set_value('Email Queue', rows[0].name, 'creation', add_to_date(now_datetime(), days=-20), update_modified=False)
    erp_queue.look()
    found = frappe.db.get_value('System Alert', alerts, 'detail')
    check('after the set time the administrators are told that it is off', not early and 'switched off' in str(found), (early, found))
    frappe.conf['cloud_features']['erp_mail_links'] = True
    DOWN[0] = True
    leave(rows), leave(rows)
    DOWN[0] = False
    check('on again, it is not given up at once', state(rows) == ['Not Sent'], state(rows))
    check('and leaves with its link', sorted(leave(rows)) == [ANNA], state(rows))
    erp_queue.look()
    check('and that alert is closed', not frappe.db.exists('System Alert', alerts))
    odd = "d'souza.o'neil&co=x@home.example"
    mails = leave(new(lambda: frappe.sendmail(recipients=[odd], subject='Odd', message='<p>Odd</p>', attachments=[{'fname': 'a.pdf', 'fcontent': b'%PDF a'}], **todo)))
    check('an address with an apostrophe gets its mail with its link', list(mails) == [odd] and token(mails[odd]), list(mails))

    # ---------- what somebody changes on the way ----------
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Changed', message='<p>Changed</p>', attachments=[{'fname': 'a.pdf', 'fcontent': b'%PDF a'}], **todo))
    frappe.db.set_value('Email Queue Recipient', {'parent': rows[0].name}, 'recipient', BEN)
    check('a mail whose recipient was changed does not leave', leave(rows) == {} and state(rows) == ['Error']
          and told(CLERK, 'The recipient of this mail was changed after it was written.'), state(rows))
    forged = new(lambda: frappe.get_doc({'doctype': 'Email Queue', 'sender': ERP_LOGIN, 'message': 'X-Cloud-Inside-Links: checked\nSubject: Own\n\nx', 'status': 'Not Sent',
                                         'recipients': [{'recipient': ANNA, 'status': 'Not Sent'}]}).insert(ignore_permissions=True))
    check('no mail comes into the queue with the word for the filter', len(forged) == 1 and 'X-Cloud' not in forged[0].message and 'Subject: Own' in forged[0].message)
    row('ToDo', 'ERP-GONE', description='Soon gone', status='Open', owner=CLERK, allocated_to=CLERK)
    gone = {'reference_doctype': 'ToDo', 'reference_name': 'ERP-GONE'}
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='File', message='<p>File</p>', attachments=[{'fname': 'a.pdf', 'fcontent': b'%PDF a'}], **gone))
    rows += new(lambda: frappe.sendmail(recipients=[BEN], subject='Print', message='<p>Print</p>', attachments=[dict(printed, name='ERP-GONE')], **gone))
    frappe.db.delete('ToDo', {'name': 'ERP-GONE'})
    check('its record deleted meanwhile: a file leaves, a print of it is refused as gone', sorted(leave(rows)) == [ANNA] and state(rows) == ['Sent', 'Error']
          and frappe.db.get_value('Email Queue', rows[1].name, 'error') == 'A file of this mail is gone.', state(rows))

    # ---------- payslips ----------
    slip = lambda number: new(lambda: frappe.get_doc('Salary Slip', f'ERP-SLIP-{number}').email_salary_slip(), HR)  # noqa: E731
    rows = slip('1')
    mails = leave(rows)
    check('a payslip goes to its employee', list(mails) == [STAFF], (list(mails), [frappe.db.get_value('ERP Mail', {'queue': r.name}, ['problem', 'tries']) for r in rows]))
    if STAFF in mails:
        check('its mail holds no amount', mails[STAFF]['Subject'] == 'Your payslip for November 2026 is ready.' and '98' not in re.sub(r'<[^>]+>|https?://\S+', '', text_of(mails[STAFF])).replace('ERP-SLIP', ''),
              text_of(mails[STAFF])[-800:])
        seen = {who: opened(lambda: service.open_company(token(mails[STAFF]), who)) for who in (STAFF, HR, CLERK, 'Administrator')}
        check('only the employee opens it, not its sender', str(seen.pop(STAFF)).startswith("b'%PDF") and set(seen.values()) == {'no_access'}, seen)
        def card(who):
            frappe.set_user(who)
            try:
                return cards._look(['mail:' + token(mails[STAFF])], who).popitem()[1]
            finally:
                frappe.set_user('Administrator')
        seen = {who: card(who) if isinstance(card(who), str) else 'open' for who in (STAFF, HR, CLERK)}
        check('its card shows its name and size to the employee only', seen == {STAFF: 'open', HR: 'no_access', CLERK: 'no_access'}, seen)
    rows = slip('2')
    mails = leave(rows)
    check('without an account it asks for a code', list(mails) == [WITHOUT] and opened(lambda: service.download(token(mails[WITHOUT]), None, 'b' * 43)) == 'code_needed', list(mails))
    def alone(what, change, back, text="The mail address for this payslip is not the employee's alone."):
        change()
        frappe.db.commit()
        rows = slip('2')
        mails = leave(rows)
        check(f'without an account: not to an address that is also {what}', mails == {} and set(state(rows)) == {'Error'}
              and told(HR, text, 'Salary Slip', 'ERP-SLIP-2'), (list(mails), state(rows)))
        back()
        frappe.db.delete('Notification Log', {'document_type': 'Salary Slip'})
        frappe.db.commit()
    frappe.get_doc('User', HR).add_roles(access.HR_HEAD_ROLE)
    address = lambda name, value: frappe.db.set_value('Employee', name, {'personal_email': value, 'prefered_email': value})  # noqa: E731
    alone('another employee\'s', lambda: frappe.db.set_value('Employee', 'ERP-EMP-1', 'personal_email', WITHOUT),
          lambda: frappe.db.set_value('Employee', 'ERP-EMP-1', 'personal_email', None))
    alone('somebody\'s account', lambda: address('ERP-EMP-2', CLERK), lambda: address('ERP-EMP-2', WITHOUT))
    field = lambda value: lambda: frappe.db.set_value('Employee', 'ERP-EMP-1', 'personal_email', value)  # noqa: E731
    alone('another employee\'s with a plus part', field('erp.without+pay@home.example'), field(None))
    def right(what, own):
        address('ERP-EMP-2', own)
        frappe.db.commit()
        rows = slip('2')
        mails = leave(rows)
        check(f'without an account: {what}', list(mails) == [own.lower()] and opened(lambda: service.download(token(mails[own.lower()]), None, 'b' * 43)) == 'code_needed',
              (list(mails), state(rows)))
        address('ERP-EMP-2', WITHOUT)
        frappe.db.commit()
    field('souza@home.example')()
    right('an apostrophe in the address, and a colleague has its end as theirs', "D'Souza@home.example")
    field(None)()
    alone('one of two in another employee\'s field', field(f'Staff <staff@home.example>, Old <{WITHOUT.upper()}>'), field(None))
    alone('another address of somebody\'s mailbox', lambda: address('ERP-EMP-2', 'old.mate@example.com'), lambda: address('ERP-EMP-2', WITHOUT))
    alone('one of two in their own field', lambda: address('ERP-EMP-2', f'{WITHOUT}, second@home.example'), lambda: address('ERP-EMP-2', WITHOUT),
          'The employee record has more than one mail address in one field.')
    address('ERP-EMP-2', 'loner@example.com')
    rows, AWAY[0] = new(lambda: frappe.get_doc('Salary Slip', 'ERP-SLIP-2').email_salary_slip(), 'Administrator'), True
    check('nobody can say whose address it is: the payslip waits', leave(rows) == {} and state(rows) == ['Not Sent'], state(rows))
    failed_long_ago(rows)
    leave(rows)
    AWAY[0] = False
    check('given up, no file is blamed, and the HR Head is told', state(rows) == ['Error'] and told(HR, 'This mail could not be prepared.', 'Salary Slip', 'ERP-SLIP-2'), state(rows))
    address('ERP-EMP-2', WITHOUT)
    frappe.db.commit()
    alone('a shared mailbox', lambda: address('ERP-EMP-2', STORES), lambda: address('ERP-EMP-2', WITHOUT))
    frappe.db.set_value('Employee', 'ERP-EMP-1', {'personal_email': 'staff@home.example', 'prefered_email': 'staff@home.example'})
    mails = leave(slip('1'))
    check('with an account, to an address outside: the link asks for the sign-in, and the mail server is told so', list(mails) == ['staff@home.example']
          and 'received-file' in text_of(mails['staff@home.example']) and mails['staff@home.example']['X-Cloud-Inside-Links'] == 'checked')
    frappe.db.set_value('Employee', 'ERP-EMP-1', {'personal_email': None, 'prefered_email': STAFF})
    check('to an address of ours no such word', leave(slip('1'))[STAFF]['X-Cloud-Inside-Links'] is None)
    rows = new(lambda: frappe.sendmail(recipients=[MATE, STAFF], subject='Slip', message='<p>x</p>', attachments=[
        {'print_format_attachment': 1, 'doctype': 'Salary Slip', 'name': 'ERP-SLIP-1'}], **todo), HR)
    mails = leave(rows)
    check('a payslip mailed to somebody else as well: only the employee gets it', list(mails) == [STAFF], list(mails))
    wrong = [r for r in queue(status='Error') if r.name in {x.name for x in rows}]
    check('the other one is refused with a plain reason, and told', [r.error for r in wrong] == ['A payslip can go only to its employee.']
          and told(HR, 'A payslip can go only to its employee.'), wrong)

    # ---------- a person's mail, and a full copy ----------
    terms = frappe.get_doc({'doctype': 'File', 'file_name': 'terms.txt', 'content': BOM, 'is_private': 1, 'attached_to_doctype': 'ToDo', 'attached_to_name': 'ERP-TODO'})
    frappe.set_user(CLERK)
    terms.insert(ignore_permissions=True)
    frappe.set_user('Administrator')
    write = dict(doctype='ToDo', name='ERP-TODO', content='<p>Here it is.</p>', subject='Order', send_email=1, print_format='Standard', print_letterhead=0,
                 attachments=json.dumps([terms.name]))
    rows = new(lambda: erp_mail.make(recipients=f'{ANNA}, {MATE}', **write))
    mails = leave(rows)
    check('a mail from the Desk: links to its PDF and to the file on the disk', sorted(mails) == [ANNA, MATE] and not any(files_of(m) for m in mails.values())
          and all('>terms' in re.sub(r'>\s+', '>', text_of(m)) and 'ERP-TODO.pdf' in text_of(m) for m in mails.values()), [text_of(m)[-3000:] for m in mails.values()])
    def also(doc, method=None):       # a rule that mails when a mail is written
        if doc.doctype == 'Communication':
            frappe.sendmail(recipients=[MATE], subject='Told', message='<p>Told</p>', attachments=[{'fname': 'x.pdf', 'fcontent': b'%PDF x'}], **todo)
    upstream_send = Communication.send_email
    Communication.send_email = lambda self, *a, **k: (also(self), upstream_send(self, *a, **k))[1]
    rows = new(lambda: erp_mail.make(recipients=f'{ANNA}, {BEN}', legal_copy=1, legal_reason='Notice under the contract', legal_note='Clause 14 asks for it.', **write))
    Communication.send_email = upstream_send
    record = frappe.get_all('Full Copy Record', fields=['name', 'files'], order_by='creation desc', limit=1)[0]
    mails = leave(rows)
    second = mails.pop(MATE)
    check('another mail of the same request has its own file, as a link', not files_of(second) and 'x.pdf' in text_of(second) and 'terms' not in text_of(second)
          and second[erp_mail_rules.FULL_COPY_HEADER] is None, text_of(second)[-900:])
    check('a full copy leaves with its files, for each recipient', sorted(mails) == [ANNA, BEN], (sorted(mails), state(rows), [
        frappe.db.get_value('ERP Mail', {'queue': r.name}, 'problem') for r in rows]))
    if mails:
        copy = mails[ANNA]
        kept = files_of(copy)
        check('exactly the recorded bytes, in base64, with one header', [f'{name}\t{len(data)}\t{erp_mail_rules.digest(data)}' for name, data in kept] == record.files.split('\n')
              and dict(kept).get(terms.file_name) == BOM and copy.get_all(erp_mail_rules.FULL_COPY_HEADER) == [record.name], (record.files, kept))
        ask = {'full_copy': record.name, 'recipients': [ANNA], 'attachments': [{'size': len(d), 'sha256': erp_mail_rules.digest(d)} for _, d in kept]}
        said = {who: bool(mail_server._full_copy(dict(ask, sender=who)).get('ok')) for who in (ERP_LOGIN, CLERK, MATE)}
        check('the mail server lets it through from the ERP only', said == {ERP_LOGIN: True, CLERK: False, MATE: False}, said)
        more = dict(ask, sender=ERP_LOGIN, attachments=ask['attachments'] + [{'size': 1, 'sha256': '0' * 64}])
        check('and with no other file', not mail_server._full_copy(more).get('ok'))

    # ---------- what the Desk shows of it ----------
    rows = new(lambda: frappe.sendmail(recipients=[ANNA], subject='Kept', message='<p>Kept</p>', attachments=[{'fname': 'k.pdf', 'fcontent': b'%PDF k'}], **todo))
    file = frappe.db.get_value('ERP Mail File', {'mail_set': frappe.db.get_value('ERP Mail', {'queue': rows[0].name}, 'mail_set')}, 'name')
    frappe.get_doc('User', HR).add_roles('System Manager')
    frappe.set_user(HR)
    doc = frappe.get_doc('ERP Mail File', file)
    doc.apply_fieldlevel_read_permissions()
    listed = opened(lambda: {'code': json.dumps(frappe.get_list('ERP Mail File', filters={'name': file}, fields=['name', 'content', 'source']), default=str)})
    frappe.set_user('Administrator')
    frappe.get_doc('User', HR).remove_roles('System Manager')      # the trial counts the administrators later
    check('an administrator sees the file\'s name, not its bytes', doc.file_name == 'k.pdf' and not doc.get('content') and not doc.get('source')
          and base64.b64encode(b'%PDF k').decode() not in listed, listed)
    frappe.db.set_value('Email Queue', rows[0].name, 'status', 'Error')
    frappe.db.sql('update `tabERP Mail` set modified=%s where queue=%s', (add_to_date(now_datetime(), days=-31), rows[0].name))
    erp_queue.sweep()
    check('beside a refused mail the bytes go after the set days', frappe.db.get_value('ERP Mail File', file, 'content') is None and frappe.db.exists('ERP Mail File', file))
    frappe.db.set_value('Email Queue', rows[0].name, 'status', 'Not Sent')
    check('sent again it does not leave without its file', leave(rows) == {} and frappe.db.get_value('Email Queue', rows[0].name, 'error') == 'A file of this mail is gone.',
          state(rows))

    # ---------- what was there before, and the ways around ----------
    frappe.conf['cloud_features']['erp_mail_links'] = False
    rows = new(lambda: frappe.sendmail(recipients=[ANNA, BEN], subject='Old', message='<p>Old</p>', attachments=[{'fname': 'old.pdf', 'fcontent': b'%PDF old'}, dict(printed)], **todo))
    check('switched off, the queue is Frappe\'s own', len(rows) == 1 and len(erp_mail_rules.files_in(rows[0].message, 0)) == 1, len(rows))
    frappe.conf['cloud_features']['erp_mail_links'] = True
    names = {r.name for r in queue()}
    mails = leave(rows)
    mails.update(leave([r for r in queue() if r.name not in names]))
    check('a mail queued before the switch leaves with links too, one each', sorted(mails) == [ANNA, BEN] and not any(files_of(m) for m in mails.values())
          and len({token(m) for m in mails.values()}) == 2, (sorted(mails), state(rows)))
    system = frappe.get_doc('System Settings')
    system.attach_view_link = system.store_attached_pdf_document = 1
    system.flags.ignore_mandatory = True
    system.save()
    held = [frappe.db.get_single_value('System Settings', field) for field in erp_senders.HELD]
    for field in erp_senders.HELD:
        frappe.db.set_single_value('System Settings', field, 1)
    erp_senders.held_off()
    check('the two switches of Frappe stay off', held == [0, 0] and [frappe.db.get_single_value('System Settings', f) for f in erp_senders.HELD] == [0, 0], held)
    call = frappe.get_attr(frappe.get_hooks('override_whitelisted_methods')['frappe.desk.page.backups.backups.schedule_files_backup'][-1])
    check('a backup\'s links are not mailed', 'Backups are not sent by mail.' in str(opened(lambda: call('x@example.com'))))
    enqueue, frappe.enqueue = frappe.enqueue, at_once
    try:
        row('Auto Email Report', 'Stock', report='Stock', format='XLSX', email_to=ANNA, user='Administrator')
        report = frappe.get_doc('Auto Email Report', 'Stock')
        plain = next(cls for cls in type(report).__mro__ if cls.__name__ == 'AutoEmailReport')
        plain.get_report_content, plain.get_html_table = lambda self: b'XLSX', lambda self, *a: '<table><tr><td>4711</td></tr></table>'
        shown = {}
        for setting in (1, 0):
            frappe.db.set_single_value('File Link Settings', 'erp_report_in_text', setting)
            del SENT[:]
            new(report.send)        # Frappe's job for these sends them itself
            mails = {people[0]: mail for people, mail, _ in SENT}
            shown[setting] = [('4711' in text_of(m), 'Stock is ready.' in text_of(m), files_of(m), 'Stock' in text_of(m) and bool(token(m))) for m in mails.values()]
        check('a scheduled report: its file a link, its table by the setting', shown == {1: [(True, False, [], True)], 0: [(False, True, [], True)]}, shown)
        request = frappe.get_doc({'doctype': 'Personal Data Download Request', 'user': CLERK, 'user_name': 'Clerk'})
        request.insert(ignore_permissions=True)
        rows = new(lambda: request.generate_file_and_send_mail({'mine': 1}))
        mails = leave(rows)
        check('"Download your data" asks for the sign-in', list(mails) == [CLERK] and '/private/files/' in text_of(mails[CLERK])
              and '_signature' not in text_of(mails[CLERK]), [text_of(m)[-700:] for m in mails.values()])
    finally:
        frappe.enqueue = enqueue

    # ---------- tidying ----------
    before = links()
    frappe.db.sql('update `tabERP Mail` set modified=%s', add_to_date(now_datetime(), days=-2))
    held = {r.mail_set for r in frappe.get_all('ERP Mail', fields=['mail_set', 'queue']) if frappe.db.get_value('Email Queue', r.queue, 'status') != 'Sent'}
    stay = {r.queue for r in frappe.get_all('ERP Mail', fields=['mail_set', 'queue']) if r.mail_set in held}
    erp_queue.sweep()
    left = frappe.get_all('ERP Mail', pluck='queue')
    # Those that were refused are still there, and with them what belongs to the same mail.
    check('a day after, what was kept beside sent mails is gone, and the links stay', set(left) == stay and 0 < len(left) < 20 and links() == before, (len(left), len(stay)))
    server.shutdown()


def tried(check, frappe_command):
    """From trial.py."""
    was = CONFIG.read_text()
    config = json.loads(was)
    config['cloud_features'] = dict(config.get('cloud_features') or {}, file_links=True, erp_mail_links=True)
    config.update(mute_emails=0, pause_scheduler=1)
    CONFIG.write_text(json.dumps(config))
    try:
        frappe_command('--site', SITE, 'clear-cache')
        done = subprocess.run([sys.executable, __file__, 'run'], capture_output=True, text=True, timeout=600)
        line = next((line for line in done.stdout.splitlines() if line.startswith('LOOK')), None)
        for what, good, seen in json.loads(line[4:]) if line else [['the run ended', False, done.stderr[-3000:]]]:
            check(what, good, seen)
    finally:
        CONFIG.write_text(was)
        frappe_command('--site', SITE, 'clear-cache')


if __name__ == '__main__' and sys.argv[1:] == ['run']:
    try:
        run()
    except BaseException:  # noqa: BLE001 - what was seen so far is told in any case
        DONE.append(['mails of the ERP: the whole run', False, traceback.format_exc()[-3000:]])
    print('LOOK' + json.dumps(DONE), flush=True)
