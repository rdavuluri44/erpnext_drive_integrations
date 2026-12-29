"""P182: files in a mail when several calls arrive at the same moment, on the real Frappe and MariaDB, with the database's
`innodb_snapshot_isolation` on (as MariaDB 11.8 has it) and off.

One server of our own code, on the same site. Only three things are set aside in its process: Drive is a folder, the virus scanner
says "clean", and the mail server's key is given here instead of in the site's config (the switch is on there: prepare.sh). Made-up people only.
"""
import base64
import concurrent.futures
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

SITE, PORT = 'new.localhost', 8003
SENDER, COLLEAGUE = 'mail.sender@example.com', 'mail.colleague@example.com'
ANNA, BEN = 'anna@customer.example', 'ben@supplier.example'
DRIVE, KEY, BROKEN = Path('/tmp/trial-drive'), '/tmp/trial-mail-key', Path('/tmp/trial-broken')
CALL = '/api/method/erpnext_drive_integrations.file_links.'


def serve():
    from erpnext_drive_integrations.file_links import drive_files, drive_history, incoming, mail_calls, sent_files, service

    def there(space_id, path):
        return DRIVE / urllib.parse.quote(f'{space_id}/{path}', safe='')

    def store(space_id, path, source, content_type=None):
        try:
            with open(there(space_id, path), 'xb') as out:
                out.write(source.read())
        except FileExistsError:
            raise drive_files.FileThere('there') from None

    def resolve(space_id, path):
        place = there(space_id, path)
        if not place.exists():
            raise drive_files.FileGone('gone')
        return {'space_id': space_id, 'path': path, 'name': path.rsplit('/', 1)[-1], 'file_id': f'{space_id}!{place.name}'[-140:],
                'size': place.stat().st_size, 'etag': '1', 'checksum': '', 'modified': '', 'type': ''}

    drive_files.store, drive_files.resolve = store, resolve
    drive_files.stream = lambda space_id, path, limit_bytes=None: iter([there(space_id, path).read_bytes()])
    drive_history.by_id = lambda file_id: {'size': 1}
    sent_files._space = lambda: 'trial$mail-files'
    incoming.scan = lambda path, *a, **k: (incoming.CLEAN, '')
    mail_calls.config = lambda: {'signature_key_file': KEY, 'networks': ['127.0.0.0/8', '::1/128']}
    plain = service.settings

    def settings():
        if BROKEN.exists():
            raise RuntimeError('something broke at ' + BROKEN.read_text())      # an error nobody expects, whose text says too much
        return plain()
    service.settings = settings
    from frappe.utils import bench_helper
    sys.argv = ['bench', 'frappe', '--site', SITE, 'serve', '--port', str(PORT), '--noreload']
    bench_helper.main()


START = '''
import json, frappe
from frappe.utils.password import update_password
frappe.init(site=%(site)r); frappe.connect()
for user in (%(sender)r, %(colleague)r):
    if not frappe.db.exists("User", user):
        frappe.get_doc({"doctype": "User", "email": user, "first_name": user.split("@")[0], "send_welcome_email": 0,
                        "roles": [{"role": "Sales User"}]}).insert(ignore_permissions=True)
    update_password(user, %(password)r)
for key, value in {"mail_put_links": 1, "company_mail_domains": "example.com", "downloads_per_address_hour": 200, "looks_per_address_hour": 600}.items():
    frappe.db.set_single_value("File Link Settings", key, value)
frappe.db.commit(); frappe.clear_cache()
print("LOOK" + json.dumps([row.name for row in frappe.get_all("Error Log", fields=["name"], limit=0)]))
'''
STATE = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
print("LOOK" + json.dumps({
  "files": frappe.get_all("Mail File", fields=["name", "state"], limit=0),
  "sendings": frappe.get_all("Mail Sending", fields=["name", "message_id", "state", "outcome"], limit=0),
  "hand_overs": frappe.get_all("Mail Hand Over", fields=["name", "sending", "state", "recipients"], limit=0),
  "links": frappe.get_all("File Link", fields=["name", "mail_hand_over", "state", "downloads_used"], limit=0),
  "errors": [[r.name, r.method, str(r.error)[-600:]] for r in frappe.get_all("Error Log", fields=["name", "method", "error"], limit=0)]}, default=str))
'''


def together(calls):
    gate = threading.Barrier(len(calls))

    def one(call):
        gate.wait()
        return call()
    with concurrent.futures.ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(one, calls))


class Mail:
    """One person's mail program, and the mail server."""

    def __init__(self, http):
        self.http, self.web = http, f'http://127.0.0.1:{PORT}'

    def ask(self, how, call, tries=8, extra=None, **more):
        """A call as an app makes it: told that another one with it still runs, it repeats."""
        import requests
        for _ in range(tries):
            answer = requests.request(how, self.web + CALL + call, headers=dict({'Host': SITE}, **(extra or {})), cookies=self.http.cookies.get_dict(), timeout=120, **more)
            if answer.status_code != 409 or 'in_progress' not in answer.text:
                break
            time.sleep(0.3)
        said = answer.json().get('message') if 'json' in answer.headers.get('Content-Type', '') else answer.content
        code = answer.json().get('code') if 'json' in answer.headers.get('Content-Type', '') else None
        return answer.status_code, said, code or answer.text[-400:]

    def post(self, call, **values):
        return self.ask('POST', 'mail_files.' + call, data={k: v if isinstance(v, str) else json.dumps(v) for k, v in values.items()})

    def lines(self, found, people, message_id):
        body = json.dumps({'v': 1, 'at': int(time.time()), 'sender': SENDER, 'from': SENDER, 'recipients': people, 'message_id': message_id,
                           'reference': found['reference']}).encode()
        mark = base64.b64encode(hmac.new(Path(KEY).read_text().encode(), body, hashlib.sha256).digest()).decode()
        import requests
        answer = requests.post(self.web + CALL + 'mail_server.lines', data=body, timeout=120,
                               headers={'Host': SITE, 'X-Signature': mark, 'Content-Type': 'application/json'})
        return answer.status_code, (answer.json().get('message') if answer.status_code < 500 else None) or {}, answer.text[-400:]


def turn(check, mail, state, name):
    from erpnext_drive_integrations.file_links import mail_sending_rules as mails, rules
    content = b'%PDF ' + secrets.token_bytes(3000)
    digest = hashlib.sha256(content).hexdigest()

    def fine(what, answers):
        bad = [(a[0], a[2]) for a in answers if a[0] != 200]
        check(f'{name}: {what}, all answered', not bad, (len(bad), bad[:3]))
        return [a[1] for a in answers if a[0] == 200]

    before, kept = state(), len(list(DRIVE.iterdir()))
    ident = secrets.token_hex(16)
    files = fine('one file started six times', together([lambda: mail.post('start', name='Offer.pdf', size=len(content), request_id=ident)] * 6))
    check(f'{name}: it is one file', len({f['file'] for f in files}) == 1, files)
    file = files[0]['file']
    fine('its piece sent four times', together([lambda: mail.ask('POST', 'mail_files.part', data={'file': file, 'start': 0}, files={'part': content})] * 4))
    done = fine('finished four times', together([lambda: mail.post('finish', file=file, sha256=digest)] * 4))
    check(f'{name}: ready, and stored once', all(d['ready'] for d in done) and len(list(DRIVE.iterdir())) == kept + 1, done)

    def prepare():
        ident, message = secrets.token_hex(16), f'{secrets.token_hex(8)}@example.com'
        found = fine('one mail prepared six times', together([lambda: mail.post(
            'prepare', files=[file], to=[ANNA, BEN, COLLEAGUE], message_id=message, request_id=ident, **{'from': SENDER})] * 6))
        check(f'{name}: it is one mail', len({f['reference'] for f in found}) == 1, len(found))
        return found[0], message
    found, message = prepare()
    now = state()
    check(f'{name}: with three hand-overs and three links', [len(now[k]) - len(before[k]) for k in ('sendings', 'hand_overs', 'links')] == [1, 3, 3],
          [len(now[k]) - len(before[k]) for k in ('sendings', 'hand_overs', 'links')])
    people = [one['recipients'] for one in found['hand_overs']]
    asked = [(each, lambda each=each: mail.lines(found, each, message)) for each in people for _ in range(3)]
    answers = fine('the mail server asks for each hand-over three times', together([call for _, call in asked]))
    check(f'{name}: every one of them is answered at once', all(a.get('ok') for a in answers), [a.get('code') for a in answers])
    by = {}
    for (each, _), said in zip(asked, answers):
        by.setdefault(each[0], set()).add(json.dumps(said, sort_keys=True))
    check(f'{name}: the same question, the same answer', all(len(v) == 1 for v in by.values()) and len(by) == 3, {k: len(v) for k, v in by.items()})

    links = {who: re.search(r'#([A-Za-z0-9_-]{43})', next(iter(by[who]))).group(1) for who in (ANNA, BEN)}
    for who, token in links.items():
        browsers = [secrets.token_urlsafe(32) for _ in range(6)]
        got = fine('six browsers press Download at the same moment', together([lambda b=b: mail.ask(
            'POST', 'public.download', json={'token': token, 'code': '', 'browser': b}) for b in browsers]))
        files = [said for said in got if isinstance(said, bytes)]
        codes = {said.get('code') for said in got if isinstance(said, dict)}
        check(f'{name}: exactly one has it without a code', files == [content] and codes == {'code_needed'}, (len(files), codes))

    reference = {'reference': found['reference']}
    fine('the app says "sent" while it asks and the mail server asks again', together(
        [lambda: mail.post('outcome', result='sent', **reference)] * 3 + [lambda: mail.post('sending', **reference)] * 3
        + [lambda each=each: mail.lines(found, each, message) for each in people]))
    row = next(s for s in state()['sendings'] if s['message_id'] == message)
    check(f'{name}: it is ended as sent', (row['state'], row['outcome']) == (mails.ENDED, 'sent'), row)

    # Taken back while the mail server asks: whoever comes first, no link stays open.
    found, message = prepare()
    reference = {'reference': found['reference']}
    fine('taken back while the mail server asks', together([lambda: mail.post('outcome', result='not_sent', **reference)] * 2 + [
        lambda each=each: mail.lines(found, each, message) for each in people for _ in range(2)]))
    now = state()
    sending = next(s for s in now['sendings'] if s['message_id'] == message)['name']
    mine = {h['name'] for h in now['hand_overs'] if h['sending'] == sending}
    left = [link for link in now['links'] if link['mail_hand_over'] in mine and link['state'] == rules.OPEN]
    check(f'{name}: no link of it is open', len(mine) == 3 and not left, left)
    late = [mail.lines(found, each, message)[1] for each in people]
    check(f'{name}: and the mail server gets none any more', all(a.get('code') == 'reference_ended' for a in late), [a.get('code') for a in late])


ROWS = '''
import json, frappe
frappe.init(site=%(site)r); frappe.connect()
from frappe.deferred_insert import save_to_db
save_to_db()
print("LOOK" + json.dumps([[r.name, r.method, r.error, r.metadata] for r in frappe.get_all("Error Log", fields=["name", "method", "error", "metadata"], limit=0)], default=str))
'''


def quiet(check, mail, rows):
    """Every call fails by an error nobody expects: what Frappe keeps of it has no secret, address or name of a file."""
    word = {key: secrets.token_urlsafe(32) for key in ('token', 'browser', 'reference', 'inside', 'broken')}
    word.update(code='code' + secrets.token_hex(9), name=f'{secrets.token_hex(9)}.pdf', to=f'{secrets.token_hex(9)}@customer.example',
                referrer=secrets.token_urlsafe(32))
    before = {row[0] for row in rows()}
    BROKEN.write_text(word['broken'])
    try:
        link = f"http://127.0.0.1:{PORT}/received-file?id={word['referrer']}"
        calls = {
            'public.look': {'token': word['token'], 'browser': word['browser']},
            'public.send_code': {'token': word['token'], 'browser': word['browser'], 'address': word['to']},
            'public.download': {'token': word['token'], 'browser': word['browser'], 'code': word['code']},
            'mail_files.start': {'name': word['name'], 'size': 5, 'request_id': secrets.token_hex(16)},
            'mail_files.prepare': {'files': ['x'], 'from': SENDER, 'to': [word['to']], 'bcc': [word['to']], 'message_id': f"{word['code']}@example.com",
                                   'inside_links': ['/received-file?id=' + word['inside']], 'request_id': secrets.token_hex(16)},
            'mail_files.sending': {'reference': word['reference']},
            'mail_files.outcome': {'reference': word['reference'], 'result': 'partly', 'missing': [word['to']]},
            'mail_files.received': {'id': word['inside']},
            'own_people.open_sent': {'token': word['token']}}
        answers = {call: mail.ask('POST', call, json=values, extra={'Referer': link})[0] for call, values in calls.items()}
    finally:
        BROKEN.unlink()
    check('files in a mail: the calls that broke answered so', set(answers.values()) == {500}, answers)
    new = [row for row in rows() if row[0] not in before]
    check('files in a mail: each of them is in the Error Log, once', sorted(row[1] for row in new) == sorted(
        f"File links: {call} failed" for call in calls), [row[1] for row in new])
    kept = json.dumps(new)
    check('files in a mail: with nothing of what it was about', not [key for key, value in word.items() if value in kept],
          [key for key, value in word.items() if value in kept])
    check('files in a mail: but with the kind of error and its place', all('RuntimeError' in row[2] and 'mail_links.py' in row[2] for row in new),
          [row[2][:200] for row in new[:2]])
    before = {row[0] for row in rows()}
    refused = [mail.ask('GET', 'api.chat_file', params={'link': 'zzzzzzzzzz', **more})[0] for more in ({}, {'preview': 1})] + [
        mail.ask('POST', 'cards.cards', json={'files': 'x'})[0], mail.ask('POST', 'mail_files.received', json={'id': 'z' * 43})[0]]
    check('files in a mail: a refusal is told', all(400 <= status < 500 for status in refused), refused)
    check('files in a mail: and is no row in the Error Log', not [row for row in rows() if row[0] not in before], [row[1:3] for row in rows() if row[0] not in before][:3])


def switched_off(check, link, password):
    """`file_links` off, as every site starts: the address of a received file leads nowhere and every call says so."""
    import requests
    http = signed_in(SENDER, password)[1]
    mail = Mail(http)
    page = requests.get(f'{mail.web}/received-file', params={'id': link}, headers={'Host': SITE}, timeout=60, allow_redirects=False, cookies=http.cookies.get_dict())
    check('files switched off: there is no page', page.status_code == 404, (page.status_code, page.text[-300:]))
    calls = {'mail_files.start': {'name': 'a.pdf', 'size': 5, 'request_id': secrets.token_hex(16)}, 'mail_files.received': {'id': link},
             'cards.cards': {'files': ['mail:' + link]}, 'public.look': {'token': 'z' * 43, 'browser': 'z' * 43}}
    said = {call: mail.ask('POST', call, json=values) for call, values in calls.items()}
    said['api.chat_file'] = mail.ask('GET', 'api.chat_file', params={'link': 'zzzzzzzzzz'})
    wrong = {call: (status, code) for call, (status, message, code) in said.items()
             if status >= 500 or 'not_available' not in (code, message.get('code') if isinstance(message, dict) else None)}
    check('files switched off: every call says so', not wrong, wrong)


def running(log):
    import requests
    server = subprocess.Popen([sys.executable, __file__, 'serve'], stdout=log, stderr=log)
    for _ in range(60):
        try:
            requests.get(f'http://127.0.0.1:{PORT}/api/method/ping', headers={'Host': SITE}, timeout=5)
            break
        except requests.RequestException:
            time.sleep(1)
    return server


def switch(on):
    for words in (('set-config', '-p', 'cloud_features', str({'file_links': on})), ('clear-cache',)):        # -p reads a Python value
        subprocess.run([sys.executable, '-m', 'frappe.utils.bench_helper', 'frappe', '--site', SITE, *words], check=True, capture_output=True)


def signed_in(user, password):
    import requests
    http = requests.Session()
    answer = requests.post(f'http://127.0.0.1:{PORT}/api/method/login', headers={'Host': SITE}, data={'usr': user, 'pwd': password}, timeout=60)
    http.cookies.set('sid', answer.cookies.get('sid'))
    return answer, http


def sent_inside(mail, name, content):
    """One file in a mail to the colleague, up to the moment it leaves: (the file, the id in the mail's link)."""
    file = mail.post('start', name=name, size=len(content), request_id=secrets.token_hex(16))[1]['file']
    mail.ask('POST', 'mail_files.part', data={'file': file, 'start': 0}, files={'part': content})
    mail.post('finish', file=file, sha256=hashlib.sha256(content).hexdigest())
    message = f'{secrets.token_hex(8)}@example.com'
    found = mail.post('prepare', files=[file], to=[COLLEAGUE], message_id=message, request_id=secrets.token_hex(16), **{'from': SENDER})[1]
    said = mail.lines(found, [COLLEAGUE], message)[1]
    return file, re.search(r'/received-file\?id=([\w-]{43})', json.dumps(said)).group(1)


def page(check, mail, colleague):
    """The link in a colleague's mail, as a browser opens it. The trial has no mail server, so nobody can say who has which mailbox."""
    import requests
    content = b'%PDF-1.7 ' + secrets.token_bytes(3000)
    _, ident = sent_inside(mail, 'Offer.pdf', content)

    def opened(http):
        return requests.get(f'{mail.web}/received-file', params={'id': ident}, headers={'Host': SITE}, timeout=60, allow_redirects=False,
                            cookies=http.cookies.get_dict() if http else {})
    own, other, guest = opened(mail.http), opened(colleague), opened(None)
    check('a file in a mail: the link opens it for the sender', (own.status_code, own.content) == (200, content), (own.status_code, own.text[:300]))
    check('a file in a mail: a colleague is told to try again while the mail server does not answer',
          other.status_code == 503 and 'We can&#39;t check your mailbox' in other.text.replace("can't", 'can&#39;t') and content not in other.content,
          (other.status_code, other.text[-400:]))
    check('a file in a mail: a visitor signs in first', guest.status_code == 302 and '/login' in guest.headers.get('Location', '') and ident not in
          guest.headers.get('Location', ''), (guest.status_code, guest.headers.get('Location')))
    return ident


def file_cards(check, mail, colleague):
    """A real picture and a real PDF, through the real picture maker in its own process, on the real tables."""
    import io
    from PIL import Image
    made = {}
    for name, form in (('Photo.jpg', 'JPEG'), ('Plan.pdf', 'PDF')):
        out = io.BytesIO()
        Image.new('RGB', (1200, 800), (30, 90, 160)).save(out, form)
        made[name] = (out.getvalue(), *sent_inside(mail, name, out.getvalue()))

    def ask(who, call, **values):
        return who.ask('POST', 'cards.' + call, json=values)
    ids = [f'mail:{ident}' for _, _, ident in made.values()] + [f'sent:{file}' for _, file, _ in made.values()]
    status, said, text = ask(mail, 'cards', files=[*ids, 'mail:' + 'z' * 43, 'nothing'])
    cards = (said or {}).get('cards') or []
    check('file cards: the sender sees both files, in the mail and among the own ones', status == 200 and [
        (c.get('may_open'), c.get('name'), c.get('kind'), c.get('show'), c.get('picture'), c.get('size')) for c in cards[:4]] == [
        (True, name, kind, 'app', True, len(made[name][0])) for name, kind in (('Photo.jpg', 'picture'), ('Plan.pdf', 'pdf'))] * 2, (status, text[:300], cards[:4]))
    check('file cards: the same content has one number', len({c.get('file') for c in cards[:4]}) == 2, [c.get('file') for c in cards[:4]])
    check('file cards: an unknown id spoils nothing', [c.get('code') for c in cards[4:]] == ['link_not_found'] * 2, cards[4:])
    for ident, name in zip(ids, made):
        status, picture, text = ask(mail, 'picture', id=ident)
        size = None
        if status == 200 and isinstance(picture, bytes):
            with Image.open(io.BytesIO(picture)) as found:
                size = (found.format, max(found.size))
        check(f'file cards: a small picture of {name}', size == ('JPEG', 256), (status, size, text[:300]))
    status, said, text = ask(colleague, 'cards', files=ids[:1])
    check('file cards: while the mail server does not answer, a colleague is told nothing of the file', status == 200 and said['cards'] == [
        {'id': ids[0], 'may_open': False, 'code': 'mailbox_unknown', 'message': said['cards'][0]['message'], 'again': True}], (status, said, text[:300]))
    status, said, text = ask(colleague, 'picture', id=ids[0])
    check('file cards: nor is the picture that is already made shown', (status, said.get('code') if isinstance(said, dict) else said) == (503, 'mailbox_unknown'), (status, text[:300]))


def tried(check, in_the_site):
    import MySQLdb
    DRIVE.mkdir(exist_ok=True)
    Path(KEY).write_text(secrets.token_hex(32))
    fill = {'site': SITE, 'sender': SENDER, 'colleague': COLLEAGUE, 'password': secrets.token_hex(12) + 'Aa!'}
    known = set(in_the_site(START % fill))
    root = MySQLdb.connect(host='db', user='root', password=os.environ.get('DB_ROOT', 'throwaway'), autocommit=True).cursor()
    with open('/bench/logs/web.txt', 'a') as log:
        server = running(log)
        try:
            answer, http = signed_in(SENDER, fill['password'])
            check('the sender of the mails signs in', answer.status_code == 200, answer.text[-300:])
            for way in ('ON', 'OFF'):
                root.execute(f'set global innodb_snapshot_isolation={way}')
                for again in (1, 2, 3):
                    turn(check, Mail(http), lambda: in_the_site(STATE % fill), f'files in a mail, snapshot isolation {way}, {again}')
            errors = [row for row in in_the_site(STATE % fill)['errors'] if row[0] not in known]
            check('files in a mail: no error was written', not errors, errors[:4])
            quiet(check, Mail(http), lambda: in_the_site(ROWS % fill))
            colleague = signed_in(COLLEAGUE, fill['password'])[1]
            link = page(check, Mail(http), colleague)
            file_cards(check, Mail(http), Mail(colleague))
            server.terminate()
            server.wait(30)
            switch(False)
            server = running(log)
            switched_off(check, link, fill['password'])
        finally:
            root.execute('set global innodb_snapshot_isolation=ON')
            server.terminate()
            server.wait(30)
            switch(True)


if __name__ == '__main__' and sys.argv[1:] == ['serve']:
    serve()
