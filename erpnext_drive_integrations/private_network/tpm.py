"""Thin clients prove themselves with their PC's TPM 2.0 (P366, steps 1-4; owner, 23 December 2026: "steps 3 and 4 on
from day 1 / we do this way"). The checks are in `tpm_proof` (no Frappe); this module keeps the state.

- `challenge` (guest, POST): a thin client sends its node name, machine key, the control server's code ('' when it
  only renews), its TPM's endorsement key (EK) and a new attestation key (AK). The ERP answers with a credential only
  that TPM opens for that AK, and keeps the challenge CHALLENGE_SECONDS, once.
- `prove` (guest, POST): the PC sends the credential's secret, a quote of PCRs 4, 7 and 9 over it and its request,
  its start log and command line. Every proof is recorded (step 2), whatever its result, as an Activity Log row
  "Thin client TPM proof: <result>: <name>". Then:
    * a TPM the admin approved (a `Thin Client TPM` record, state Approved, the same node name), with a start of ours
      (condition c): with a code, the approval service approves it at once (step 3: "approved", no approval page);
      without one, its key is renewed (step 4: "renewed");
    * any other TPM that passed the proof: "recorded", and kept for the admin's approval of that code
      (`pin_after_approval`): the admin's typed match is on the TPM's six characters, so the admin approves that
      exact TPM (condition a). The PC shows today's approval page.
  A failed proof is refused with its code: the PC shows today's approval page.
- `forget` (the Devices page's remove and expire): a thin client removed or expired by the admin loses its TPM's
  record, so it cannot approve or renew itself back; its next approval is the admin's again.
- `register_released_start` (System Manager; the release script, through `bench execute`): one release's starts.json.
- `weekly_line` (scheduler, weekly): one line to the admin's inbox with the week's proofs by result (step 2).

Settings (app_settings, owner only): thinclient_tpm_self_approve (yes), thinclient_tpm_renew (yes). Fixed: at most
MAX_CHALLENGES open challenges, 120 proofs per address and hour, pending TPMs kept as long as a waiting entry
(thinclient_waiting_minutes). Written with AI assistance (Claude).
"""
import base64
import binascii
import datetime
import hashlib
import json
import os
import re
import time

import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules
from erpnext_drive_integrations.private_network import tpm_proof as proof

CHALLENGES = 'p366:tpm-challenges'
PENDING = 'p366:tpm-pending'
MAX_CHALLENGES = 200      # fixed: anyone may ask, so at most this many open challenges at once
MAX_PENDING = 100
LOG_SUBJECT = 'Thin client TPM proof'
RECORD = 'Thin Client TPM'
RELEASED = 'Thin Client Released Start'
SOURCE = 'private-network'
CHALLENGE_ID = re.compile(r'[0-9a-f]{32}')
FACT_KEYS = ('manufacturer', 'vendor', 'firmware', 'kind')   # step 1's reading, sent along for the record


def _whitelist(**kwargs):
    return frappe.whitelist(**kwargs)


def _limited(fn):
    """Per address and hour, as the waiting message (a PC asks twice per start). Without Frappe's rate limiter every
    call is refused: the calls are open to anyone."""
    import functools
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='Thin client TPM proof: Frappe\'s rate limiter is missing')
            frappe.throw('Not available.', frappe.PermissionError)
        return refused
    return rate_limit(limit=120, seconds=3600, methods=['POST'], ip_based=True, user_based=False)(fn)


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _setting(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key) == 'yes'


def _b64(value, code, limit):
    try:
        raw = base64.b64decode(value or '', validate=True)
    except (binascii.Error, ValueError, TypeError):
        raw = b''
    if not raw or len(raw) > limit:
        _refuse('This is not a thin client\'s proof.', code)
    return raw


def _address():
    return str(getattr(frappe.local, 'request_ip', '') or '')[:45]


def _log(result, name, ok, detail):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{LOG_SUBJECT}: {result}: {name or "-"}'[:140],
                    'status': 'Success' if ok else 'Failed', 'user': frappe.session.user, 'operation': '',
                    'content': json.dumps(detail, sort_keys=True)[:2000]}).insert(ignore_permissions=True)


def _facts(raw):
    try:
        data = json.loads(raw) if isinstance(raw, str) and raw else {}
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    return {k: re.sub(r'[^A-Za-z0-9 ._:-]', '', str(data.get(k) or ''))[:40] for k in FACT_KEYS}


def _record(ek_id):
    if not frappe.db.exists(RECORD, ek_id):
        return None
    return frappe.get_doc(RECORD, ek_id)


def _released():
    return frappe.get_all(RELEASED, fields=['version', 'shim', 'loader', 'kernel', 'initrd', 'cmdline'],
                          limit_page_length=500)


def _now():
    from frappe.utils import now_datetime
    return now_datetime()


def _service():
    config = rules.service_config(frappe.conf.get('cloud_thinclient_approval'))
    if not config:
        raise rules.RuleError('not set up', 'not_available')
    return rules.Service(config)


@_whitelist(allow_guest=True, methods=['POST'])
@_limited
def challenge(name=None, machine_key=None, code=None, ek=None, ak=None, ek_cert=None, facts=None, session_key=None):
    """The first half: a credential for this TPM and AK. Answers {"ok", "id", "credential" (base64, tpm2-tools' file
    format), "seconds"}. session_key (P394): the public half of the key this start signs its sessions with; the answer
    then has "session_key": true, and the quote is over it too (`tpm_proof.nonce`)."""
    from erpnext_drive_integrations.private_network import thinclient_keys
    session_key = session_key if thinclient_keys.well_formed(session_key) else ''
    if not frappe.conf.get('cloud_thinclient_approval'):
        _refuse('Not available.', 'not_available')
    code = re.sub(r'\s+', '', code or '')
    try:   # the name and machine key as in the waiting message; a code only when it asks to be approved
        rules.announced(code or 'renew-only', machine_key, name)
        if rules.pc_of(name)[1]:   # a desk has no TPM of its own; its PC's proof is never the desk's
            raise rules.RuleError('This is not a thin client\'s message.', 'not_a_thin_client')
    except rules.RuleError as error:
        _refuse(str(error), error.code)
    ek_raw, ak_raw = _b64(ek, 'ek_malformed', 1024), _b64(ak, 'ak_malformed', 1024)
    try:
        ek_area, ak_area = proof.check_ek(ek_raw), proof.check_ak(ak_raw)
        ak_name = proof.name(ak_area)
    except proof.Refused as error:
        _log(error.code, name, False, {'step': 'challenge', 'address': _address()})
        frappe.db.commit()
        _refuse('This TPM cannot prove this thin client.', error.code)
    entries = frappe.cache.hgetall(CHALLENGES) or {}
    now = time.time()
    for key, entry in entries.items():
        if not isinstance(entry, dict) or now - float(entry.get('at') or 0) > proof.CHALLENGE_SECONDS:
            frappe.cache.hdel(CHALLENGES, key)
    if len(frappe.cache.hgetall(CHALLENGES) or {}) >= MAX_CHALLENGES:
        _refuse('Too many thin clients are proving themselves now. Try again in a minute.', 'busy')
    secret = os.urandom(proof.SECRET_BYTES)
    id_object, encrypted_seed = proof.make_credential(ek_area, ak_name, secret)
    challenge_id = os.urandom(16).hex()
    cert = b''
    if ek_cert:
        try:
            cert = base64.b64decode(ek_cert, validate=True)[:4096]
        except (binascii.Error, ValueError):
            cert = b''
    frappe.cache.hset(CHALLENGES, challenge_id, {
        'secret_sha256': hashlib.sha256(secret).hexdigest(), 'ak': base64.b64encode(ak_raw).decode(),
        'ek_name': proof.name(ek_area).hex(), 'ek_id': proof.tpm_id(ek_area), 'ek': base64.b64encode(ek_raw).decode(), 'six': proof.tpm_code(ek_area), 'code': code, 'machine_key': machine_key,
        'name': name, 'at': now, 'ek_cert': base64.b64encode(cert).decode(), 'facts': _facts(facts), 'address': _address(), 'session_key': session_key})
    more = {'session_key': True} if session_key else {}
    return {**more, 'ok': True, 'id': challenge_id, 'seconds': proof.CHALLENGE_SECONDS,
            'credential': base64.b64encode(proof.credential_file(id_object, encrypted_seed)).decode()}


@_whitelist(allow_guest=True, methods=['POST'])
@_limited
def prove(id=None, secret=None, quote=None, signature=None, log=None, cmdline=None, key_signature=None):  # noqa: A002 - the form's name
    """The second half. Answers {"ok": true, "result": "approved" | "renewed" | "recorded", "tpm": six}; a failed proof
    is refused with its code (the PC then shows today's approval page). key_signature (P394): the session key's own word
    that this proof is its start's; read only when the proof fails (`thinclient_keys.after_failure`)."""
    challenge_id = id if isinstance(id, str) and CHALLENGE_ID.fullmatch(id) else ''
    found = frappe.cache.hgetall(CHALLENGES) or {}
    entry = found.get(challenge_id) if challenge_id else None
    if challenge_id:
        frappe.cache.hdel(CHALLENGES, challenge_id)   # once, whatever happens below
    name = (entry or {}).get('name')
    detail = {'step': 'prove', 'address': _address()}
    if entry:
        detail.update(tpm=entry['ek_id'][:16], code_letters=entry['six'], facts=entry.get('facts') or {},
                      ek_cert=bool(entry.get('ek_cert')), renew=not entry.get('code'))
    from erpnext_drive_integrations.private_network import thinclient_keys
    record = _record(entry['ek_id']) if entry else None
    approved = bool(record and record.state == 'Approved')
    released = _released() if approved else None
    firmware_ok = json.loads(record.firmware_programs or '[]') if approved else ()
    try:
        if not entry:
            raise proof.Refused('challenge_unknown')
        checked = proof.verify(entry, _b64(secret, 'secret_mismatch', 64), _b64(quote, 'quote_malformed', 4096),
                               _b64(signature, 'quote_malformed', 4096), _b64(log, 'log_malformed', proof.LOG_MAX),
                               str(cmdline or '')[:4096], released, firmware_ok)
    except proof.Refused as error:
        _log(error.code, name, False, detail)
        thinclient_keys.after_failure(entry, challenge_id, key_signature)
        frappe.db.commit()
        _refuse('The TPM proof did not pass; the thin client waits for an approval.', error.code)
    if record and record.state == 'Blocked':
        _log('tpm_blocked', name, False, detail)
        thinclient_keys.after_failure(entry, challenge_id, key_signature)
        frappe.db.commit()
        _refuse('This TPM is blocked; the thin client waits for an approval.', 'tpm_blocked')
    if not approved:
        return _recorded(entry, checked, detail)
    if record.node_name != entry['name']:
        _log('tpm_other_name', name, False, dict(detail, approved_as=record.node_name))
        thinclient_keys.after_failure(entry, challenge_id, key_signature)
        frappe.db.commit()
        _refuse('This TPM was approved for another thin client; it waits for an approval.', 'tpm_other_name')
    thinclient_keys.after_tpm(entry)
    frappe.db.commit()     # it stays, also when the renewal below is refused
    if entry['code']:
        if not _setting('thinclient_tpm_self_approve'):
            return _recorded(entry, checked, dict(detail, self_approve='off'))
        try:
            result = _service().approve({'code': entry['code'], 'machine_key': entry['machine_key'],
                                         'name': entry['name']})
        except rules.RuleError as error:
            _log(error.code, name, False, detail)
            frappe.db.commit()
            _refuse(str(error), error.code)
        outcome = 'approved'
    else:
        if not _setting('thinclient_tpm_renew'):
            _log('renew_off', name, False, detail)
            frappe.db.commit()
            _refuse('Renewing by the TPM is switched off.', 'renew_off')
        try:
            result = _service().renew(entry['machine_key'], entry['name'])
        except rules.RuleError as error:
            _log(error.code, name, False, detail)
            frappe.db.commit()
            _refuse(str(error), error.code)
        outcome = 'renewed'
    record.db_set({'last_proof_on': _now(), 'last_result': outcome}, update_modified=False)
    _log(outcome, name, True, dict(detail, node_id=result['node_id'], until=result['until']))
    if outcome == 'approved':
        _alert('approved-itself', name, f'Thin client {name} (device {result["node_id"]}) approved itself with its '
               f'TPM, which the admin approved before. It is on the network until {result["until"] or "its expiry"}.')
    return {'ok': True, 'result': outcome, 'tpm': entry['six'], 'until': result['until']}


def _recorded(entry, checked, detail):
    """A TPM that proved itself but is not approved (yet): kept for the admin's approval of this code."""
    if entry['code']:
        pending = frappe.cache.hgetall(PENDING) or {}
        if len(pending) >= MAX_PENDING:
            for key in sorted(pending, key=lambda k: float((pending[k] or {}).get('at') or 0))[:len(pending) // 2]:
                frappe.cache.hdel(PENDING, key)
        frappe.cache.hset(PENDING, f'{entry["code"]}:{entry["six"]}', {
            'ek_id': entry['ek_id'], 'six': entry['six'], 'name': entry['name'], 'machine_key': entry['machine_key'],
            'firmware': (checked.get('start') or {}).get('firmware') or [], 'facts': entry.get('facts') or {},
            'ek_cert': entry.get('ek_cert') or '', 'ek': entry.get('ek') or '', 'at': time.time()})
    _log('recorded', entry['name'], True, detail)
    return {'ok': True, 'result': 'recorded', 'tpm': entry['six']}


def pin_after_approval(entry):
    """waiting._approve, after the approval service approved `entry`: the admin typed this TPM's six characters, so
    the TPM this PC proved for this code is pinned to its node name (state Approved). Nothing when the PC proved no
    TPM for it, or another one; a blocked TPM stays blocked. Never undoes the approval."""
    try:
        key = f'{entry["code"]}:{entry.get("tpm") or ""}'
        pending = (frappe.cache.hgetall(PENDING) or {}).get(key)
        if not isinstance(pending, dict) or pending.get('six') != entry.get('tpm') or \
                pending.get('name') != entry['name'] or pending.get('machine_key') != entry['machine_key']:
            return
        from erpnext_drive_integrations.custom_hr import app_settings
        if time.time() - float(pending.get('at') or 0) > app_settings.value('thinclient_waiting_minutes') * 60:
            return
        frappe.cache.hdel(PENDING, key)
        values = {'node_name': entry['name'], 'tpm_code': pending['six'], 'approved_by': frappe.session.user,
                  'approved_on': _now(), 'firmware_programs': json.dumps(pending['firmware']),
                  'maker': ' '.join(v for v in (pending.get('facts') or {}).values() if v)[:140],
                  'ek_certificate': 1 if pending.get('ek_cert') else 0}
        values.update(_trust(pending))
        record = _record(pending['ek_id'])
        if record and record.state == 'Blocked':
            return
        if record:
            record.update(dict(values, state='Approved'))
            record.save(ignore_permissions=True)
        else:
            frappe.get_doc(dict(values, doctype=RECORD, ek_sha256=pending['ek_id'], state='Approved')
                           ).insert(ignore_permissions=True)
        _log('pinned', entry['name'], True, {'tpm': pending['ek_id'][:16], 'by': frappe.session.user,
                                             'trust': values['trust'], 'why': values['trust_detail']})
    except Exception:  # noqa: BLE001 - the approval is done and logged; the pin only saves the next approval
        frappe.log_error(title='Thin client TPM: the approved TPM was not pinned')


TRUST_MAKER, TRUST_KEY = 'Maker certificate', 'Pinned by key'


def _trust(pending):
    """Conditions (b) and (e): how this TPM is trusted at its first approval (tpm_makers.check), for its record.
    Never stops the pin: a failure of the check is "pinned by key"."""
    from erpnext_drive_integrations.private_network import tpm_makers
    try:
        ek_area = proof.check_ek(base64.b64decode(pending.get('ek') or ''))
        got = tpm_makers.check(base64.b64decode(pending.get('ek_cert') or ''), ek_area)
    except Exception:  # noqa: BLE001 - recorded as pinned by key
        got = {'trust': 'key', 'maker': '', 'why': 'check_failed'}
    if got['trust'] == 'maker':
        return {'trust': TRUST_MAKER, 'trust_detail': got['maker']}
    return {'trust': TRUST_KEY, 'trust_detail': got['why']}


def trust_counts():
    """{trust: count} of the approved TPMs (the weekly line)."""
    counts = {}
    for row in frappe.get_all(RECORD, filters={'state': 'Approved'}, fields=['trust']):
        kind = row.get('trust') or TRUST_KEY
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def forget(name):
    """The Devices page removed or expired thin client `name`: its TPM records go, so it cannot approve or renew
    itself back (P366's way around the admin's remove, closed); its signing keys go too (P394)."""
    from erpnext_drive_integrations.private_network import thinclient_keys
    thinclient_keys.forget(name)
    try:
        for row in frappe.get_all(RECORD, filters={'node_name': name}, pluck='name'):
            frappe.delete_doc(RECORD, row, ignore_permissions=True)
            _log('forgotten', name, True, {'tpm': row[:16], 'by': frappe.session.user})
    except Exception:  # noqa: BLE001 - logged; the admin can delete the record on its page
        frappe.log_error(title='Thin client TPM: the record of a removed thin client was not deleted')


@_whitelist(methods=['POST'])
def register_released_start(start=None):
    """One release's starts.json (release_starts.py), so its starts may approve themselves. System Manager only."""
    if rules.ADMIN_ROLE not in frappe.get_roles():
        _refuse('Only the admin registers released starts.', 'not_allowed', frappe.PermissionError)
    try:
        data = proof.released_entry(json.loads(start) if isinstance(start, str) else start)
    except (ValueError, TypeError) as error:
        _refuse(f'Not a release\'s starts.json: {error}', 'not_a_release')
    if frappe.db.exists(RELEASED, data['version']):
        doc = frappe.get_doc(RELEASED, data['version'])
        doc.update(data)
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(dict(data, doctype=RELEASED)).insert(ignore_permissions=True)
    return {'ok': True, 'version': data['version']}


def _alert(kind, name, detail):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert(SOURCE, alerts.validate({
                'key': f'thinclient-tpm-{kind}-{stamp}'[:80].lower(), 'severity': 'info',
                'title': f'Private network: thin client {kind.replace("-", " ")} ({name})'[:140],
                'detail': detail[:2000], 'link': '/app/thin-client-tpm'}))
    except Exception:  # noqa: BLE001 - logged in the Activity Log already
        pass


def weekly_counts(subjects):
    """{result: count} from the week's Activity Log subjects."""
    counts = {}
    for subject in subjects:
        parts = str(subject or '').split(': ')
        if len(parts) >= 3 and parts[0] == LOG_SUBJECT:
            counts[parts[1]] = counts.get(parts[1], 0) + 1
    return counts


def weekly_line():
    """Step 2's weekly line to the admin's inbox: the week's TPM proofs by result."""
    from frappe.utils import add_days
    since = add_days(_now(), -7)
    subjects = frappe.get_all('Activity Log', filters={'subject': ['like', f'{LOG_SUBJECT}: %'],
                                                       'creation': ['>=', since]}, pluck='subject',
                              limit_page_length=100000)
    counts = weekly_counts(subjects)
    text = ', '.join(f'{n} {k}' for k, n in sorted(counts.items(), key=lambda kv: -kv[1])) or 'none'
    trusted = trust_counts()
    pinned = (f'Approved TPMs: {trusted.get(TRUST_MAKER, 0)} by maker certificate, '
              f'{trusted.get(TRUST_KEY, 0)} pinned by key.')
    week = datetime.date.today().isocalendar()
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert(SOURCE, alerts.validate({
                'key': f'thinclient-tpm-week-{week[0]}-{week[1]:02d}', 'severity': 'info',
                'title': 'Thin clients: TPM proofs this week',
                'detail': f'TPM proofs in the last 7 days: {text}. {pinned} Each proof is an Activity Log row '
                          f'"{LOG_SUBJECT}: ...".',
                'link': '/app/activity-log'}))
    except Exception:  # noqa: BLE001 - the rows are the record; the line is a summary
        frappe.log_error(title='Thin client TPM: the weekly line was not written')
    return counts
