"""How the ERP learns that a mail with a file link arrived (P397): the mail server puts a copy of the mail and its own
slip about it into one mailbox (`integrations/mail/file_mail.py`), and this job empties that mailbox every minute.

* The mailbox is a queue: a mail is destroyed only after its work is committed. While the ERP is down the mails wait;
  a mail handled twice does nothing twice (`file_requests.noticed`). The company's copy is in the archive (P69).
* A copy is believed only together with a slip that speaks of the same sender and Message-ID. A copy whose slip does
  not come within `SLIP_WAIT` is dropped: it did not pass the mail server's script.
* Only the mail text we were sent is read here. No link in it is ever opened.
* While the switch is off the mailbox is emptied unread: the mail server's script goes on until it is rolled back.
* **A copy of the site never reads the other's mailbox:** the credential file says for which one it was made (`tier`,
  from the mail set-up's profile), and a test copy takes only `test`, production only `production`.
* A mailbox that could not be emptied for `ALERT_AFTER` raises an alert in the admin inbox, which ends by itself.

Private site config `cloud_file_requests` (never in this repository; docs/guides/file-requests.md):
`jmap_url` (the mail server as the ERP reaches it), `mailbox_file` (JSON `login`, `secret`, `tier` of the mailbox, readable by
the Frappe user only), `slip_key_file` (the secret the script writes into its slips), `keep_days` (the mail archive's
keeping time, default 2557, at least 365). The first three are written by the mail set-up.
"""
import base64
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import frappe

from erpnext_drive_integrations.file_links import incoming, request_rules as asks

CORE, MAIL = 'urn:ietf:params:jmap:core', 'urn:ietf:params:jmap:mail'
BATCH = 60
ROUNDS = 10                         # at most this many batches a minute
MAIL_BYTES = 100 * 1024 * 1024
SLIP_WAIT = timedelta(minutes=15)   # a copy without its slip, or a slip without its copy
RETRY_FOR = timedelta(days=1)       # a mail that cannot be read or handled is tried again so long
ALERT_AFTER = 30 * 60
LOCK = 'file_requests_intake'
EMPTIED = 'file-requests-emptied-at'    # when the mailbox was last read to its end (`mail_queued.py` asks)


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


def tier():
    """Which site this is. A copy of production's data carries the marker of a test copy in its own site config."""
    copy = frappe.conf.get('cloud_test_copy') or os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test'
    return 'test' if copy else 'production'


class Mailbox:
    """The mailbox over JMAP with its own app password. Every address is on `jmap_url`, whatever the server's session
    names (it names the public address)."""

    def __init__(self):
        self.base = config()['jmap_url'].rstrip('/')
        login = json.loads(_read(config()['mailbox_file']))
        if login.get('tier') != tier():
            raise ValueError('this mailbox belongs to another site')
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


def poll(run=None):
    """Every minute. One run at a time; a mail that fails is left for the next run and logged, the others go on."""
    from erpnext_drive_integrations.file_links import file_requests
    if not config().get('jmap_url'):
        return
    from frappe.utils.synchronization import filelock
    try:
        with filelock(LOCK, timeout=1):
            box, began = Mailbox(), int(time.time())
            if file_requests.feature_on():
                if _empty(box, slip_key(), run or incoming.Run()):
                    frappe.cache.set_value(EMPTIED, began)
            else:
                _discard(box)
    except Exception as error:  # noqa: BLE001 - the next minute tries again; no address or secret in the log
        if type(error).__name__ == 'LockTimeoutError':
            return
        frappe.db.rollback()
        log('File requests: the mailbox could not be emptied', error)
        _alert(False)
    else:
        _alert(True)


def log(title, error):
    """At most one entry an hour of each kind."""
    if frappe.cache.set(frappe.cache.make_key('file-requests-logged:' + title), 1, ex=3600, nx=True):
        frappe.log_error(title=title, message=type(error).__name__ if error else '')


def _alert(good):
    """The admin inbox hears once of a mailbox that is not emptied, and once that it is again."""
    since, told, now = 'file-requests-failing-since', 'file-requests-alert', int(time.time())
    if good:
        frappe.cache.delete_value(since)
        if not frappe.cache.get_value(told):
            return
    else:
        first = frappe.cache.get_value(since)
        if not first:
            frappe.cache.set_value(since, now)
        if not first or now - int(first) < ALERT_AFTER or frappe.cache.get_value(told):
            return
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('file_links', alerts.validate({
                'key': 'file-requests-mailbox', 'severity': 'warning', 'state': 'resolved' if good else 'open',
                'title': 'File requests: the mailbox could not be emptied', 'detail': 'docs/guides/file-requests.md'}))
            frappe.db.commit()
        if good:
            frappe.cache.delete_value(told)
        else:
            frappe.cache.set_value(told, 1)
    except Exception as error:  # noqa: BLE001 - the error log has the reason already
        frappe.db.rollback()
        log('File requests: the alert could not be written', error)


def _discard(box):
    """Switched off: what the mail server's script still copies goes away unread."""
    for _ in range(ROUNDS):
        rows = box.oldest()
        box.destroy([row['id'] for row in rows])
        if len(rows) < BATCH:
            return


def _empty(box, key, run):
    """Answers whether it came to the end of the mailbox."""
    position = 0
    for _ in range(ROUNDS):
        rows = box.oldest(position)
        if not rows:
            return True
        position += _batch(box, rows, key, run)
        if len(rows) < BATCH:
            return True
    return False


def _age(row):
    received = datetime.fromisoformat(str(row['receivedAt']).replace('Z', '+00:00'))
    if received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)
    return _utc_now() - received


def _utc_now():
    return datetime.now(timezone.utc)


def _batch(box, rows, key, run):
    """Handle one batch; answers how many mails stay before the next one. A copy and its slip arrive together but may stand
    on both sides of a batch's end: one without the other near the end of a full batch is read again with the next."""
    from erpnext_drive_integrations.file_links import file_requests, mail_queued
    hosts, slips, copies, done, stay = asks.file_hosts(), {}, [], [], set()
    edge = {row['id'] for row in rows[-max(1, min(10, BATCH // 6)):]} if len(rows) >= BATCH else set()
    again = set()
    for row in rows:
        if int(row.get('size') or 0) > MAIL_BYTES:
            done.append(row['id'])
            continue
        try:
            raw = box.raw(row)
        except (urllib.error.HTTPError, ValueError) as error:       # this one mail; a server that is away stops the run
            if _age(row) > RETRY_FOR:
                _drop(row, done, error)
            else:
                stay.add(row['id'])
            continue
        try:
            slip = asks.read_slip(raw, key)
            mail = None if slip else asks.read_mail(raw, hosts)
        except Exception as error:  # noqa: BLE001 - the same bytes fail the same way every time
            _drop(row, done, error)
            continue
        if slip:
            slips.setdefault((slip.sender, slip.id), []).append((slip, row))
        else:
            copies.append((mail, row))
    used, kept = set(), set()
    for mail, row in copies:
        found = slips.get((mail.sender, mail.id), []) if mail.sender and mail.id else []
        if not found:
            if mail.sender and mail.id and (_age(row) < SLIP_WAIT or row['id'] in edge):
                stay.add(row['id'])
                again.update({row['id']} & edge)
            else:
                done.append(row['id'])
            continue
        used.add((mail.sender, mail.id))
        try:
            finished, problem = file_requests.arrived(mail, [slip for slip, _ in found], _age(row), run), None
            frappe.db.commit()
        except Exception as error:  # noqa: BLE001 - one bad mail must not stop the queue
            frappe.db.rollback()
            log('File requests: a mail could not be handled yet', error)
            finished, problem = False, error
        if finished:
            done.append(row['id'])
        elif problem and _age(row) > RETRY_FOR:
            _drop(row, done, problem)
        else:       # with no problem its file only finds no room to wait in: as long as that takes
            kept.add((mail.sender, mail.id))
            stay.add(row['id'])
    for pair, found in slips.items():
        for slip, row in found:
            if slip.user:
                try:
                    file_requests.written(slip)
                    mail_queued.slip(slip)
                    frappe.db.commit()
                except Exception as error:  # noqa: BLE001 - as above
                    frappe.db.rollback()
                    if _age(row) > RETRY_FOR:
                        _drop(row, done, error)
                    else:
                        log('File requests: a mail could not be handled yet', error)
                        stay.add(row['id'])
                    continue
            elif pair in kept or (pair not in used and (_age(row) < SLIP_WAIT or row['id'] in edge)):
                stay.add(row['id'])
                if pair not in used:
                    again.update({row['id']} & edge)
                continue
            done.append(row['id'])
    frappe.db.commit()
    box.destroy(done)
    left = [row['id'] for row in rows if row['id'] in stay]
    return next((n for n, ident in enumerate(left) if ident in again), len(left))


def _drop(row, done, error):
    """A mail nobody can handle goes, and each one is in the error log. It was delivered and is in the archive."""
    frappe.log_error(title='File requests: a mail could not be read or handled; it is dropped',
                     message=type(error).__name__ if error else 'not scanned')
    done.append(row['id'])


def tell_admins(key, is_open, title, severity='warning', detail='docs/guides/file-requests.md'):
    """One alert of ours in the admin inbox (P53): opened once and closed once, by what the inbox itself says, so nothing
    is told twice or forgotten when a cache is emptied. No file, person or address stands in it."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if not alerts.enabled():
            return
        now = frappe.db.get_value(alerts.DOCTYPE, {'alert_key': f'file_links:{key}'}, ['status', 'detail'], as_dict=True) or {}
        # Again while it is open only when its text is another one: a list in it has changed.
        if (now.get('status') == 'Open') != bool(is_open) or (is_open and str(now.get('detail') or '').strip() != detail.strip()):
            alerts.upsert('file_links', alerts.validate({
                'key': key, 'severity': severity, 'state': 'open' if is_open else 'resolved', 'title': title,
                'detail': detail}))
        frappe.db.commit()
    except Exception as error:  # noqa: BLE001 - an alert that cannot be written stops nothing else
        frappe.db.rollback()
        log('File requests: the alert could not be written', error)


def admins_know(key):
    """Whether another check has told the administrators of the same fault already."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        return any(str(ident).endswith(':' + key) for ident in frappe.get_all(
            alerts.DOCTYPE, filters={'status': 'Open', 'alert_key': ['like', f'%:{key}']}, pluck='alert_key'))
    except Exception:  # noqa: BLE001 - then ours is the one
        return False
