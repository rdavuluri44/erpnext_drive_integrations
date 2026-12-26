"""How the ERP learns that a mail with a file link arrived (P397): the mail server puts a copy of the mail and its own
slip about it into one mailbox (`integrations/mail/file_mail.py`), and this job empties that mailbox every minute.

* The mailbox is a queue: a mail is destroyed only after its work is committed. While the ERP is down the mails wait;
  a mail handled twice does nothing twice (`file_requests.noticed`). The company's copy is in the archive (P69).
* A copy is believed only together with a slip that speaks of the same sender and Message-ID. A copy whose slip does
  not come within `SLIP_WAIT` is dropped: it did not pass the mail server's script.
* Only the mail text we were sent is read here. No link in it is ever opened.

Private site config `cloud_file_requests` (never in this repository; docs/guides/file-requests.md):
`jmap_url` (the mail server as the ERP reaches it), `mailbox_file` (JSON `login`, `secret` of the mailbox, readable by
the Frappe user only), `slip_key_file` (the secret the script writes into its slips), `keep_days` (the mail archive's
keeping time, default 2557, at least 365). The first three are written by the mail set-up.
"""
import base64
import gzip
import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import frappe

from erpnext_drive_integrations.file_links import request_rules as asks

CORE, MAIL = 'urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail'
BATCH = 60
ROUNDS = 10                         # at most this many batches a minute
MAIL_BYTES = 100 * 1024 * 1024
SLIP_WAIT = timedelta(minutes=15)   # a copy without its slip, or a slip without its copy
RETRY_FOR = timedelta(days=1)       # a file the scanner could not be asked about is tried again so long
LOCK = 'file_requests_intake'


def config():
    return frappe.conf.get('cloud_file_requests') or {}


def keep_days():
    days = asks.number(config().get('keep_days'))
    return days if days and days >= 365 else asks.KEEP_DAYS


def _read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read().strip()


def slip_key():
    return _read(config()['slip_key_file'])


class Mailbox:
    """The mailbox over JMAP with its own app password. Every address is on `jmap_url`, whatever the server's session
    names (it names the public address)."""

    def __init__(self):
        self.base = config()['jmap_url'].rstrip('/')
        login = json.loads(_read(config()['mailbox_file']))
        self.auth = 'Basic ' + base64.b64encode(f"{login['login']}:{login['secret']}".encode()).decode()
        session = json.loads(self._open('/jmap/session'))
        self.account = session['primaryAccounts'][MAIL]
        parts = urllib.parse.urlsplit(session['downloadUrl'].replace('{', '%7B').replace('}', '%7D'))
        self.download = (parts.path + ('?' + parts.query if parts.query else '')).replace('%7B', '{').replace('%7D', '}')

    def _open(self, path, body=None, limit=16 * 1024 * 1024):
        request = urllib.request.Request(self.base + path, data=body and json.dumps(body).encode(), headers={
            'Authorization': self.auth, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError('the answer is too large')
        return gzip.decompress(data) if data[:2] == b'\x1f\x8b' else data

    def call(self, method, arguments):
        answer = json.loads(self._open('/jmap', {'using': [CORE, MAIL], 'methodCalls': [
            [method, dict(arguments, accountId=self.account), 'a']]}))
        name, result, _ = answer['methodResponses'][0]
        if name == 'error' or result.get('notDestroyed'):
            raise ValueError(f'the mail server refused {method}')
        return result

    def oldest(self, position=0):
        ids = self.call('Email/query', {'sort': [{'property': 'receivedAt'}], 'position': position,
                                        'limit': BATCH})['ids']
        rows = self.call('Email/get', {'ids': ids, 'properties': ['id', 'blobId', 'receivedAt', 'size']})['list'] \
            if ids else []
        order = {ident: n for n, ident in enumerate(ids)}
        return sorted(rows, key=lambda row: order[row['id']])

    def raw(self, row):
        path = self.download
        for name, value in (('accountId', self.account), ('blobId', row['blobId']), ('name', 'mail.eml'),
                            ('type', 'message/rfc822')):
            path = path.replace('{' + name + '}', urllib.parse.quote(str(value), safe=''))
        return self._open(path, limit=MAIL_BYTES)

    def destroy(self, ids):
        if ids:
            self.call('Email/set', {'destroy': list(ids)})


def poll():
    """Every minute. One run at a time; a mail that fails is left for the next run and logged, the others go on."""
    from erpnext_drive_integrations.file_links import file_requests
    if not file_requests.feature_on() or not config().get('jmap_url'):
        return
    from frappe.utils.synchronization import filelock
    try:
        with filelock(LOCK, timeout=1):
            _empty(Mailbox(), slip_key())
    except Exception as error:  # noqa: BLE001 - the next minute tries again; no address or secret in the log
        if type(error).__name__ != 'LockTimeoutError':
            _tell(error)


def _tell(error):
    if frappe.cache.set(frappe.cache.make_key('file-requests-intake-logged'), 1, ex=3600, nx=True):
        frappe.log_error(title='File requests: the mailbox could not be emptied', message=type(error).__name__)


def _empty(box, key):
    position = 0
    for _ in range(ROUNDS):
        rows = box.oldest(position)
        if not rows:
            return
        position += _batch(box, rows, key)
        if len(rows) < BATCH:
            return


def _age(row):
    received = datetime.fromisoformat(str(row['receivedAt']).replace('Z', '+00:00'))
    if received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)
    return _utc_now() - received


def _utc_now():
    return datetime.now(timezone.utc)


def _batch(box, rows, key):
    """Handle one batch; answers how many mails stay."""
    from erpnext_drive_integrations.file_links import file_requests
    hosts, slips, copies, done, stay = asks.file_hosts(), {}, [], [], 0
    for row in rows:
        if int(row.get('size') or 0) > MAIL_BYTES:
            done.append(row['id'])
            continue
        raw = box.raw(row)
        slip = asks.read_slip(raw, key)
        if slip:
            slips.setdefault((slip.sender, slip.id), []).append((slip, row))
        else:
            copies.append((asks.read_mail(raw, hosts), row))
    used = set()
    for mail, row in copies:
        found = slips.get((mail.sender, mail.id), []) if mail.sender and mail.id else []
        if not found:
            if mail.sender and mail.id and _age(row) < SLIP_WAIT:
                stay += 1
            else:
                done.append(row['id'])
            continue
        used.add((mail.sender, mail.id))
        try:
            finished = file_requests.arrived(mail, [slip for slip, _ in found])
            frappe.db.commit()
        except Exception as error:  # noqa: BLE001 - one bad mail must not stop the queue
            frappe.db.rollback()
            _tell(error)
            finished = False
        if finished or _age(row) > RETRY_FOR:
            done.append(row['id'])
        else:
            used.discard((mail.sender, mail.id))
            stay += 1
    for pair, found in slips.items():
        for slip, row in found:
            if slip.user:
                file_requests.written(slip)
            elif pair not in used and _age(row) < (RETRY_FOR if _waits(copies, pair) else SLIP_WAIT):
                stay += 1
                continue
            done.append(row['id'])
    frappe.db.commit()
    box.destroy(done)
    return stay


def _waits(copies, pair):
    return any((mail.sender, mail.id) == pair for mail, _ in copies)
