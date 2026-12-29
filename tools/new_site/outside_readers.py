"""P409, on the real Frappe with all our apps: an outside reader opens no kind of record, also none that is shared with everybody, and the
check for the test site (outside_access/check.py) says so when it is not true. And one of them signs in, reads, is stopped, and the next answers are
looked at as their page gets them. Called by trial.py. Made-up records only.
"""
import base64
import hashlib
import html
import json
import re
import secrets
import subprocess
import sys
import time
from http.cookies import SimpleCookie
from pathlib import Path

START = '''
import json, frappe
frappe.init(site="new.localhost"); frappe.connect()
from erpnext_drive_integrations.outside_access import check, door
'''
# With chat set up (nothing answers there), so that a saved account is written into the sign-in registry: "seen" shows that it would be.
WELL = START + '''
import tempfile
from pathlib import Path
from erpnext_drive_integrations.chat_rooms import sync
from erpnext_drive_integrations.portal import sso
sso.STATE_PATH = str(Path(tempfile.mkdtemp()) / "sessions.sqlite3")
frappe.conf.chat_rooms = {"url": "http://127.0.0.1:9", "server_name": "chat.example", "token": "made-up"}
frappe.get_doc({"doctype": "User", "email": "seen@example.com", "first_name": "Seen", "send_welcome_email": 0}).insert(ignore_permissions=True)
frappe.db.rollback()
said = check.every_kind()
said["waiting"] = [row["user"] for row in sync._waiting("SELECT user FROM chat_follow")]
print("LOOK" + json.dumps({**said, "left": frappe.db.exists("User", check.WHO), "shares": frappe.db.count("DocShare", {"everyone": 1})}, default=str))
'''
# The same with the part taken out that closes shares: the check has to name what is open then.
WITHOUT = START + '''
door.no_shares = lambda: None
print("LOOK" + json.dumps(check.every_kind(), default=str))
'''
# As a request does it: a workbook that everybody may read, asked for by somebody of the company and by an outside reader.
STAFF = START + '''
from erpnext_drive_integrations.outside_access import readers
frappe.db.commit = lambda *a, **k: None
book = frappe.get_doc({"doctype": "Insights Workbook", "title": "Made up"}).insert(ignore_permissions=True)
share = frappe.get_doc({"doctype": "DocShare", "share_doctype": "Insights Workbook", "share_name": book.name, "everyone": 1, "read": 1})
share.name = "made-up-share"
share.db_insert()
now = readers.clock()
readers.everybody = lambda: {"reader@example.com": [{"case": "x", "starts": now - 60, "ends": now + 60, "on": True}]}
answers = {}
for who in ("staff@example.com", "reader@example.com"):
    door.no_shares()
    door.no_shares()
    try:
        listed = frappe.get_list("Insights Workbook", pluck="name", user=who)
    except frappe.PermissionError:
        listed = []
    answers[who] = [bool(frappe.has_permission("Insights Workbook", "read", doc=book.name, user=who)), str(book.name) in map(str, listed)]
frappe.db.rollback()
print("LOOK" + json.dumps(answers))
'''

SITE, PORT, ORIGIN = 'new.localhost', 8004, 'https://new.localhost'
READER = 'reader.stop@example.com'
STATE, CLAIMS = '/tmp/trial-outside.sqlite3', Path('/tmp/trial-outside-claims')
API = '/api/method/erpnext_drive_integrations.outside_access.'
# An access that was approved, and the person's browser. The sign-in service is not here, so the approval itself is not tried.
LET_IN = START + '''
from erpnext_drive_integrations.outside_access import browser_key, readers, rules, service
now = readers.clock()
doc = frappe.get_doc({"doctype": rules.CASE, "firm": "Made up", "department": "None", "state": rules.APPROVED, "people": [{"user": %(reader)r}],
                      "projects": [{"project": "None"}], "kinds": sorted(rules.KINDS)[0], "reads_on": "Own laptop", "first_day": frappe.utils.today(),
                      "last_day": frappe.utils.add_days(frappe.utils.today(), 5), "reason": "Made up", "asked_by": "Administrator", "starts": now - 3600, "ends": now + 86400})
doc.flags.outside_access = doc.flags.ignore_links = True
doc.insert(ignore_permissions=True)
service._account(%(reader)r)
browser_key._keep(%(reader)r, {"browser_key": %(key)r, "made_at": now})
frappe.db.commit()
print("LOOK" + json.dumps({"case": doc.name, "ends": now + 86400}))
'''
# The stop as it is; who presses it is said here. The department and the project this access names do not exist (any more).
STOP = START + '''
from erpnext_drive_integrations.outside_access import service
from erpnext_drive_integrations.portal import sso
sso.STATE_PATH = %(state)r
checked = "no"
try:
    service._save(frappe.get_doc(service.rules.CASE, %(case)r), warned=1)
except frappe.LinkValidationError:
    checked = "yes"
frappe.db.rollback()
frappe.clear_messages()
service._staff, service.is_head = lambda: "Administrator", lambda *a: True
service.stop(%(case)r)
print("LOOK" + json.dumps({"checked": checked, "state": frappe.db.get_value(service.rules.CASE, %(case)r, "state"), "on": frappe.db.get_value("User", %(reader)r, "enabled")}))
'''


def serve():
    """Our own server on the same site, with the common sign-in on. Set aside is only the sign-in service: its answer is read from a file."""
    import types

    import frappe
    from erpnext_drive_integrations.portal import sso
    plain = frappe.init

    def init(*args, **more):
        done = plain(*args, **more)
        frappe.local.conf.update({'cloud_sso_enforced': 1, 'host_name': ORIGIN, 'cloud_cookie_host_only': 1})
        return done
    frappe.init = init
    said = types.SimpleNamespace(access_token_response=types.SimpleNamespace(text='{"id_token": "made-up"}'), get=lambda *a, **k: types.SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {'email': READER, 'sub': 'made-up-reader', 'email_verified': True}))
    sso.STATE_PATH = STATE
    sso.init_state()
    sso.consume_oauth_state = lambda state: '/outside-read'
    sso.get_oauth2_flow = lambda name: types.SimpleNamespace(get_auth_session=lambda **k: said)
    sso.get_oauth2_providers = lambda: {'authentik': {'api_endpoint': 'none'}}
    sso.get_redirect_uri = lambda name: ORIGIN
    sso.decode_token = lambda token: json.loads(CLAIMS.read_text())
    from frappe.utils import bench_helper
    sys.argv = ['bench', 'frappe', '--site', SITE, 'serve', '--port', str(PORT), '--noreload']
    bench_helper.main()


class Browser:
    """What their browser does: it keeps the cookies, holds the key and signs (public/outside-key.js)."""

    def __init__(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        self.key, self.cookies, self.csrf = ec.generate_private_key(ec.SECP256R1()), {}, ''
        self.public = base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).decode()

    def ask(self, how, path, headers=None, **more):
        import requests
        answer = requests.request(how, f'http://127.0.0.1:{PORT}{path}', allow_redirects=False, timeout=120, headers={
            'Host': SITE, 'Cookie': '; '.join(f'{name}={value}' for name, value in self.cookies.items()), **(headers or {})}, **more)
        for line in answer.raw.headers.getlist('Set-Cookie'):       # by hand: a cookie marked for https does not go to this server by itself
            for name, one in SimpleCookie(line).items():
                self.cookies[name] = one.value
        return answer

    def sign(self, kind, *parts):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils
        said = json.dumps(['unformat-outside-browser-1', kind, ORIGIN, *parts], separators=(',', ':')).encode()
        r, s = utils.decode_dss_signature(self.key.sign(said, ec.ECDSA(hashes.SHA256())))
        return base64.b64encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')).decode()

    def call(self, name):
        path, body, at, once = API + 'api.' + name, '{}', int(time.time()), secrets.token_hex(16)
        signature = self.sign('call', path, at, once, hashlib.sha256(body.encode()).hexdigest())
        answer = self.ask('POST', path, data=body, headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Frappe-CSRF-Token': self.csrf,
                                                           'X-Outside-Proof': f'{at}.{once}.{signature}'})
        try:
            return answer.status_code, answer.json()
        except ValueError:
            return answer.status_code, {}


def stopped(check, in_the_site):
    import requests
    browser = Browser()
    case = in_the_site(LET_IN % {'reader': READER, 'key': browser.public})
    now = int(time.time())
    CLAIMS.write_text(json.dumps({'sub': 'made-up-reader', 'sid': 'made-up-session', 'auth_time': now, 'unformat_outside': {'case': case['case'], 'ends': case['ends'], 'place': 'laptop'}}))
    with open('/bench/logs/web.txt', 'a') as log:
        server = subprocess.Popen([sys.executable, __file__, 'serve'], stdout=log, stderr=log)
        try:
            for _ in range(60):
                try:
                    requests.get(f'http://127.0.0.1:{PORT}/api/method/ping', headers={'Host': SITE}, timeout=5)
                    break
                except requests.RequestException:
                    time.sleep(1)
            for path in ('/outside-start', '/outside-office'):
                answer = browser.ask('GET', path)
                check(f'the page {path} opens for somebody who is not signed in', answer.status_code == 200 and 'outside-key.js' in answer.text, (answer.status_code, answer.text[:300]))
            answer = browser.ask('GET', '/outside-read')
            check('their page leads to the sign-in, not for good', answer.status_code == 302 and answer.headers.get('Location', '').endswith('/login'), (answer.status_code, answer.headers.get('Location')))
            answer = browser.ask('GET', '/api/method/frappe.integrations.oauth2_logins.custom/authentik', params={'code': 'x', 'state': 'y'})
            held = re.search(r'outsideKey\.signIn\((\{.*?\})\)', answer.text)
            check('the sign-in waits for the signature of the browser', answer.status_code == 200 and held, (answer.status_code, answer.text[-600:]))
            held = json.loads(held.group(1)) if held else {'challenge': '', 'csrf': '', 'action': '/'}
            answer = browser.ask('POST', held['action'], data={'challenge': held['challenge'], 'csrf_token': held['csrf'], 'signature': browser.sign('signin', held['challenge'])})
            check('then it leads to their page', answer.status_code == 302 and answer.headers.get('Location', '').endswith('/outside-read'), (answer.status_code, answer.headers.get('Location'), answer.text[-600:]))
            answer = browser.ask('GET', '/outside-read')
            data = re.search(r'<script type="application/json" id="data">(.*?)</script>', answer.text, re.S)
            check('their page opens', answer.status_code == 200 and data and 'outside-read.js' in answer.text, (answer.status_code, html.unescape(answer.text[-600:])))
            try:
                known = json.loads(data.group(1)) if data else {}
            except ValueError:
                known = {}
            check('and its script can read what it needs', known.get('name') == READER and known.get('csrf'), data and data.group(1)[:80])
            browser.csrf = known.get('csrf') or ''
            for name in ('mine', 'still'):
                status, said = browser.call(name)
                check(f'signed in: the call {name} answers', status == 200 and (said.get('message') or {}).get('ends') == case['ends'], (status, str(said)[:600]))
            said = in_the_site(STOP % {'reader': READER, 'case': case['case'], 'state': STATE})
            check('an ordinary change of an access checks what it names', said['checked'] == 'yes', said)
            check('the stop works also when the project and the department are gone, and switches the account off', (said['state'], said['on']) == ('Stopped', 0), said)
            for turn in ('first', 'second'):
                status, said = browser.call('still')
                print(f'    the {turn} answer after the stop: {status}, code {said.get("code")}')
                check(f'after the stop the {turn} question is refused in a way their page knows',
                      status in (401, 403) and said.get('code') in (None, 'outside_ended', 'outside_sign_in_again') and 'ends' not in str(said), (status, str(said)[:300]))
        finally:
            server.terminate()
            server.wait(30)


def tried(check, in_the_site):
    said = in_the_site(WELL)
    print('   ', {key: len(value) if isinstance(value, list) else value for key, value in said.items()})
    print('    not tried:', said['not_tried'])
    check('an outside reader opens no kind of record', said['open'] == [], said['open'][:60])
    check('nor one of the account itself', said['own'] == [], said['own'])
    check('hundreds of kinds were asked', said['kinds'] > 500, said['kinds'])
    # On a new site the rows of DefaultValue belong to no record, only to Frappe's own word for the site's defaults.
    left = [each for each in said['not_tried'] if each[1] != 'virtual' and each != ['DefaultValue', 'no record above']]
    check('every kind that is a table was tried', not left, left)
    check('the check leaves nothing behind', not said['left'], said['left'])
    check('nor in the sign-in registry, where any other new account waits for chat', said['waiting'] == ['seen@example.com'], said['waiting'])
    without = in_the_site(WITHOUT)
    named = {kind for what, kind, _ in without['open'] if what in ('read when shared', 'list when shared')}
    check('without the part that closes shares the check names the kinds that open', len(named) > 100, without['open'][:20])
    check('and counts the own account apart', any(kind == 'User' for _, kind, _ in without['own']), without['own'])
    answers = in_the_site(STAFF)
    check('a workbook shared with everybody: the company reads it, an outside reader does not',
          answers == {'staff@example.com': [True, True], 'reader@example.com': [False, False]}, answers)
    print('One of them signs in and is stopped')
    stopped(check, in_the_site)


if __name__ == '__main__' and sys.argv[1:] == ['serve']:
    serve()
