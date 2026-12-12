"""Mail alerts on the phone (P149; owner, 1 December 2026): the mail server's signed webhook in, content-free alerts
out through the phones' push path (`mobile_push`). The rules are in `mail_rules.py`.

Private site config `cloud_mail_alerts` (never in this repository; see `integrations/mail/README.md`):
- `signature_key_file` and, while the key is being changed, `previous_signature_key_file`: files readable by the
  Frappe user only and outside the site folder, each holding a key the mail server may sign with;
- `jmap_url`: the mail server's address as the ERP reaches it;
- `account_reader_file`: the JSON file the mail set-up writes (`login`, `secret`) for its account-listing login,
  which may only list accounts (`sysAccountGet`).
`cloud_mail_logins` (optional, private): {ERP user: mail login}, the same table as the sign-in service's mail scope;
without it a person's mail login is their own address. Only enabled system users count.

Admin settings (Notification Service Settings): `mail_alerts` (on), `mail_quiet_at_night` (on), and the numbers
in `mail_rules.LIMITS`. `cloud_features.mail_alerts: false` switches it off too.

A refusal answers 403 without raising: Frappe rolls back the request's writes when a method raises, and the record
of a refused signature (the admin inbox alert, the error log) must stay.
"""
import base64
import datetime
import gzip
import json
import urllib.request

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime

from erpnext_drive_integrations.notifications import mail_rules, rules, service

CACHE = 'cloud_mail_alerts:'
REFUSED_ALERT_AFTER = 5          # refused signatures within REFUSED_WINDOW before the admin inbox is told
REFUSED_WINDOW = 600
DRIFT_ALERT_AFTER = 3            # batches whose every event was too old, within REFUSED_WINDOW, before the inbox is told


def _config():
    return frappe.conf.get('cloud_mail_alerts') or {}


def _read_file(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read().strip()


def _doc():
    try:
        return frappe.get_cached_doc(service.SETTINGS)
    except Exception:   # noqa: BLE001 - the settings may not exist before the migrate
        return {}


def _switch(name, default=True):
    value = _doc().get(name)
    return default if value in (None, '') else bool(int(value))


def numbers():
    """The admin's four numbers, checked; a stored value out of its limits falls back to its default."""
    doc = _doc()
    try:
        return mail_rules.settings({name: doc.get(name) for name in mail_rules.LIMITS})
    except mail_rules.RuleError:
        _log_once('settings', 'Mail alerts: a setting is out of its limits; the defaults apply.')
        return mail_rules.settings()


def enabled():
    return (service._feature('mail_alerts') and service._feature('mobile_push') and bool(_config().get('signature_key_file'))
            and _switch('mail_alerts'))


def _log_once(key, text):
    """A fixed text, at most once an hour per kind of trouble: the same failure on every event must not fill the log."""
    if _once('logged:' + key, 3600):
        frappe.log_error('Mail alerts', text)


def _keys():
    config, keys = _config(), []
    for name in ('signature_key_file', 'previous_signature_key_file'):
        if config.get(name):
            try:
                keys.append(_read_file(config[name]))
            except (OSError, ValueError):
                _log_once('key-' + name, f'Mail alerts: the file named by {name} could not be read.')
    return keys


def _key(name):
    return frappe.cache.make_key(CACHE + name)


def _count(name, seconds):
    """An atomic counter shared by all workers, kept for `seconds` from its first count."""
    key = _key(name)
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, seconds)
    return count


def _tell_inbox(key, title, detail):
    """One warning in the admin inbox, at most once an hour per key; it must never break the webhook."""
    if not _once('told:' + key, 3600):
        return
    try:
        from erpnext_drive_integrations.admin_alerts import api as inbox
        if inbox.enabled():
            inbox.upsert('mail-alerts', {'key': key, 'severity': 'warning', 'state': 'open', 'title': title,
                                         'detail': detail, 'host': '', 'link': ''})
    except Exception as error:   # noqa: BLE001
        _log_once('inbox', 'Mail alerts: the admin inbox could not be told (' + type(error).__name__ + ').')


def _refused():
    """Count refused signatures; tell the admin inbox, at most once an hour, when they keep coming."""
    count = _count('refused', REFUSED_WINDOW)
    if count >= REFUSED_ALERT_AFTER:
        _tell_inbox('signature-refused', 'Mail alerts: webhook calls with a wrong signature',
                    f'{count} or more in {REFUSED_WINDOW // 60} minutes. Check the key files on the mail server and '
                    'the ERP (a change of key, or someone calling the method).')


def _too_old():
    """Every event of a batch was too old: most likely the two servers' clocks differ."""
    _log_once('too-old', "Mail alerts: every event of a batch was older than its limit; check both servers' clocks.")
    if _count('too-old', REFUSED_WINDOW) >= DRIFT_ALERT_AFTER:
        _tell_inbox('clock-drift', "Mail alerts: the mail server's events arrive too old",
                    'Every event of several batches was older than its limit, so no mail alert went out. Check the '
                    'clocks of the mail server and the ERP (time sync), or a delay between them.')


def _refuse(status, text):
    """Answer `status` without raising, so the request's writes (the log, the inbox alert) are committed."""
    frappe.local.response['http_status_code'] = status
    return {'alerts': 0, 'error': text}


def _accounts():
    """The mail server's accounts (id, type, names, groups), through the account-listing login."""
    config = _config()
    reader = json.loads(_read_file(config['account_reader_file']))
    credential = base64.b64encode((reader['login'] + ':' + reader['secret']).encode()).decode()
    body = json.dumps({'using': ['urn:ietf:params:jmap:core'],
                       'methodCalls': [['x:Account/get', {'properties': ['id', '@type', 'name', 'emailAddress',
                                                                         'memberGroupIds']}, 'a']]}).encode()
    request = urllib.request.Request(config['jmap_url'].rstrip('/') + '/jmap', data=body, headers={
        'Authorization': 'Basic ' + credential, 'Content-Type': 'application/json'})
    del credential, reader
    with urllib.request.urlopen(request, timeout=15) as response:
        data = response.read()
    if data[:2] == b'\x1f\x8b':
        data = gzip.decompress(data)
    name, result, _ = json.loads(data)['methodResponses'][0]
    if name == 'error':
        raise ValueError('The mail server refused the account list.')
    return result.get('list') or []


def directory(limits, missing=()):
    """{'owners': {mailbox: users}, 'groups': {account: its shared groups}}, kept for `mail_owners_seconds`. A mailbox
    not in it forces one refresh, at most once a minute."""
    cached = frappe.cache.get_value(CACHE + 'directory')
    if cached is not None and (not any(m not in cached['owners'] for m in missing) or not _once('forced', 60)):
        return cached
    users = frappe.get_all('User', filters={'enabled': 1, 'user_type': 'System User',
                                            'name': ['not in', ['Guest', 'Administrator']]}, pluck='name')
    accounts = _accounts()
    logins = mail_rules.logins_by_address(users, frappe.conf.get('cloud_mail_logins'))
    table = {'owners': mail_rules.owners(accounts, logins),
             'groups': mail_rules.shared_groups(accounts, limits['mail_group_max_members'])}
    frappe.cache.set_value(CACHE + 'directory', table, expires_in_sec=limits['mail_owners_seconds'])
    return table


def _once(key, seconds):
    """True the first time within `seconds`: one atomic Redis SET NX EX, shared by all workers, so two workers can
    never both pass."""
    if not seconds:
        return True
    return bool(frappe.cache.set(_key(key), 1, ex=int(seconds), nx=True))


def _send(found, limits):
    from erpnext_drive_integrations.mobile_push import sender
    table = directory(limits, {mail_rules.jmap_id(a) for _, _, a, _ in found})
    alerts = mail_rules.changes(found, lambda mailbox: table['groups'].get(mailbox, []))
    in_day = rules._in_day(now_datetime(), service.timing())
    quiet = _switch('mail_quiet_at_night')
    sent = 0
    for kind, mailbox in alerts:
        users = table['owners'].get(mailbox) or []
        if not users:
            continue
        if kind == mail_rules.READ and not _once('read:' + mailbox, limits['mail_read_every_seconds']):
            continue
        recently = kind == mail_rules.NEW_MAIL and not _once('sounded:' + mailbox, limits['mail_sound_every_seconds'])
        extra = {'sound': mail_rules.sound(kind, in_day, quiet, recently)}
        if kind == mail_rules.READ:
            extra['what'] = 'mail'  # ML-A1: the phone clears its mail alert for this mark (a mail read elsewhere)
        sender.send(users, kind, marks={user: mailbox for user in users}, extra=extra, include_actor=True)
        sent += 1
    return sent


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=60)
def stalwart_events():
    """The mail server's webhook. Refused unless signed with a current key; the body is never stored or logged, and
    anything that goes wrong after the signature check is logged as a fixed text with the error's type only."""
    if not enabled():
        return {'alerts': 0, 'ignored': True}
    body = frappe.request.get_data(cache=False) or b''
    if len(body) > mail_rules.MAX_BODY:
        return _refuse(413, 'too large')
    if not mail_rules.signed(_keys(), body, frappe.get_request_header('X-Signature')):
        del body
        _refused()
        return _refuse(403, 'not signed')
    try:
        payload = json.loads(body)
        del body
        limits = numbers()
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        fresh, too_old = mail_rules.events(payload, now, limits['mail_max_age_seconds'])
        if too_old and not fresh:
            _too_old()
        remember = limits['mail_max_age_seconds'] + mail_rules.REMEMBER_EXTRA_SECONDS
        found = [e for e in fresh if _once('event:' + e[0], remember)]
        del payload
        return {'alerts': _send(found, limits) if found else 0}
    except (ValueError, mail_rules.RuleError):
        _log_once('batch', 'Mail alerts: a signed batch could not be read.')
        return {'alerts': 0}
    except Exception as error:   # noqa: BLE001 - see the docstring: no traceback with local values
        _log_once('failed-' + type(error).__name__, 'Mail alerts failed (' + type(error).__name__ + ').')
        return {'alerts': 0}
