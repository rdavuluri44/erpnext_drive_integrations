"""Field attendance phones and the face part (P135; MD's decisions, confirmed by the owner on 30 November 2026).

* **Who gets the face part:** the people who register faces or take field attendance: HR, the Field Attendance
  Manager, and the supervisors, engineers and project managers of an enabled site. It is taken away when that ends:
  at the phone's next contact the answer says `wipe`, and a daily sweep marks it on the phone's record.
* **Only attested phones:** the app makes a key pair in the phone's secure hardware with a one-time challenge from
  the server (`challenge`, kept 10 minutes, used once) and sends the key's certificate chain (`register`).
  `attestation.verify` checks the chain to Google's roots, the locked bootloader, the maker's system, our app's
  package and signing certificate (both from private site config `custom_hr_face` -> `attestation`), and Google's
  revocation list (fetched daily, the last good copy kept). The key must also be able to open what the server seals
  to it (face_crypto.key_can_receive). A refused phone gets no face data, and the refusal is kept on its record.
* **The face download** (`download`): the face numbers of every registered, active worker, sealed to that phone's
  attested key (face_crypto.py), with a version number and only the changes since the phone's version (deletions
  first), in pages. Every answer to a phone also carries `phone`: whether it keeps the face part, whether it must
  wipe, and the two time limits.
* **The add-on files** (`addon_manifest`, `addon_file`): the face part's files and the optional voice file, read-only,
  from the site's private folder `face-addon/` (see the README); no file is in this repository.
"""
import hashlib
import json
import os
import pickle
import re
import secrets
import time

from datetime import timedelta

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.custom_hr import face_crypto, face_offline, face_service, handshake
from erpnext_drive_integrations.custom_hr.access import (SUPERVISOR, VERIFIER, engineer_anywhere, is_manager,
                                                         project_manager_anywhere, require_user, site_ids, member_site_ids)

PHONE = 'Field Face Phone'
CHANGE = 'Field Face Change'
DEVICE_ID = re.compile(r'[A-Za-z0-9_-]{16,80}')
CHALLENGE_SECONDS = 600
MAX_CHAIN = 10
MAX_CERT_BYTES = 16384
PAGE = 200
STATUS_URL = 'https://android.googleapis.com/attestation/status'
STATUS_FILE = 'attestation-status.json'
ADDON_FOLDER = 'face-addon'
ADDON_KINDS = ('face', 'voice', 'notice')
refuse = face_service.refuse
ROLE_GONE = 'The role no longer uses face attendance.'
# P144 (owner, 1 December 2026, decision 12): the load test's stand-in for the hardware check, test site only.
TEST_STAND_IN = 'custom_hr_face_test_stand_in_until'  # site config: when the stand-in ends (the site's local time)
TEST_STAND_IN_OLD = 'custom_hr_face_test_stand_in'  # the first form (true/false); it switches nothing on any more
STAND_IN_MAX_HOURS = 8
# The made-up accounts of the private seed tool and the load test (no real person). P220: on `example.net`, a reserved
# name (RFC 2606) that Frappe 16.63.1 accepts for a new User (User.validate_email_domain refuses `.invalid` outside
# tests) and that the runtime render leaves alone (tools/render_runtime.py rewrites the placeholder `.com` domain only).
QA_DOMAIN = 'attendance-qa.example.net'
STAND_IN_CODE = 'test_stand_in'
STAND_IN_GONE = 'The test stand-in for the hardware check is off; a made-up phone keeps nothing.'
LOAD_WORKER_NUMBER = 'P144-LOAD-'  # the employee number load_test gives its made-up workers (they have no login)


# ---------- the test site's stand-in for the hardware check (P144 load test) ----------

def test_copy():
    return os.environ.get('CLOUD_DEPLOYMENT_TIER') == 'test' and frappe.conf.get('cloud_test_copy') is True


def test_stand_in_on():
    """The stand-in works only on a marked test copy (the same marker as P38's restore checks: the deployment tier
    `test` and site config `cloud_test_copy`), and only until the time in its own site config key, at most
    STAND_IN_MAX_HOURS ahead: a later time, a value that is not a date, or a true/false switch keeps it off. The
    production profile can never carry the key (operations/bootstrap.configure refuses it, and every deploy removes it
    from the test site too) and the drift check reports it."""
    value = frappe.conf.get(TEST_STAND_IN)
    if not test_copy() or not value or isinstance(value, (bool, int, float)):
        return False
    try:
        until = get_datetime(value)
    except (TypeError, ValueError):
        return False
    now = now_datetime()
    return bool(until) and now < until <= now + timedelta(hours=STAND_IN_MAX_HOURS)


def made_up(user):
    return str(user or '').casefold().endswith('@' + QA_DOMAIN)


def test_stand_in_for(user):
    """Only made-up accounts of the seed's domain may use it, never a real person, even on the test site."""
    return test_stand_in_on() and made_up(user)


def stand_in_phone(doc):
    return (doc.get('attestation_code') or '') == STAND_IN_CODE


def test_stand_in_state():
    """Read-only, for the drift check (`bench --site <site> execute ...face_phone.test_stand_in_state`): yes/no and a
    count, never a value. `switch` is true when either key is set at all, whatever the tier; `stand_in_phones`
    counts the phones registered with the stand-in that still hold their face part."""
    return {'tier': os.environ.get('CLOUD_DEPLOYMENT_TIER') or '',
            'switch': TEST_STAND_IN in frappe.conf or TEST_STAND_IN_OLD in frappe.conf, 'active': test_stand_in_on(),
            'stand_in_phones': frappe.db.count(PHONE, {'attestation_code': STAND_IN_CODE, 'state': 'Active'})}


def end_stand_in(name):
    """A phone registered with the stand-in loses its face part for good (it wipes at its next contact)."""
    frappe.db.set_value(PHONE, name, {'state': 'Revoked', 'face_granted': 0, 'revoked_at': now_datetime(),
                                      'revoked_kind': 'attestation', 'revocation_lifted': 0,
                                      'revoked_reason': STAND_IN_GONE}, update_modified=False)


def end_stand_in_phones():
    """Every phone registered with the stand-in loses its face part. Safe on any site; answers how many."""
    names = frappe.get_all(PHONE, filters={'attestation_code': STAND_IN_CODE, 'state': 'Active'}, pluck='name',
                           limit=10000)
    for name in names:
        end_stand_in(name)
    return len(names)


def _register_stand_in(user, device_id, certificates):
    """Register a made-up phone without Google's chain: the load test sends one self-signed certificate holding a
    P-256 or RSA key it made, so the server still seals the face download to a key only that client can open.
    Every rule after the hardware check is the same as for a real phone. Logged, and marked on the phone's record."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    try:
        leaf = x509.load_der_x509_certificate(bytes(certificates[0]))
        public_key_der = leaf.public_key().public_bytes(serialization.Encoding.DER,
                                                        serialization.PublicFormat.SubjectPublicKeyInfo)
        kind = face_crypto.key_kind(public_key_der)
    except (ValueError, TypeError, face_crypto.KeyUnsupported):
        refuse('This test phone’s key cannot receive face data.', 'phone_key_unsupported')
    key_sha256 = hashlib.sha256(public_key_der).hexdigest()
    if revoked_for(key_sha256=key_sha256):
        refuse('This phone’s face part was removed. HR or the admin must lift that first.', 'phone_revoked',
               frappe.PermissionError)
    doc = _phone(user, device_id) or frappe.get_doc(dict(doctype=PHONE, user=user, device_id=device_id))
    if doc.get('state') == 'Revoked' and not doc.get('revocation_lifted'):
        refuse('This phone’s face part was removed. HR or the admin must lift that first.', 'phone_revoked',
               frappe.PermissionError)
    doc.update(dict(attestation_code=STAND_IN_CODE, security_level='TestStandIn', verified_boot_state='TestStandIn',
                    device_locked=0, os_patch_level=None, package=STAND_IN_CODE, attested_at=now_datetime(),
                    last_contact=now_datetime(), state='Active', face_granted=1,
                    public_key=face_crypto.b64(public_key_der), key_kind=kind, key_sha256=key_sha256,
                    chain_serials=json.dumps(chain_serials(certificates)), revoked_at=None, revoked_by=None,
                    revoked_reason=None, revoked_kind=None, revocation_lifted=0))
    _save(doc)
    frappe.logger('custom_hr').warning(f'face phone registered with the test stand-in (no hardware check): '
                                       f'{user} {hashlib.sha256(device_id.encode()).hexdigest()[:12]}')
    frappe.local.response['attestation_code'] = STAND_IN_CODE
    return {'phone': doc.name, **answer_state(doc)}


# ---------- who may have the face part ----------

def needs_face_part(user):
    """HR, the admin, or an enabled member of an enabled site as supervisor or engineer: the people
    who register faces or take field attendance. Not project managers (the MD and the owner, 1 December 2026): they
    decide on the server and need no face files. A project manager at any site gets none, whatever other roles they
    hold (owner, 1 December 2026, G1). P141 makes this list the admin setting `face_part_roles`."""
    if project_manager_anywhere(user):
        return False
    # Owner, 1 December 2026 (P159, 11): supervisors, engineers, HR Execs (at their sites), the HR Head and the
    # admin only; not every HR User.
    from erpnext_drive_integrations.custom_hr import teams
    if is_manager(user) or teams.is_hr_head(user) or teams.hr_exec_sites(user):
        return True
    roles = set(frappe.get_roles(user))
    if not ({SUPERVISOR, VERIFIER} & roles):
        return False
    # P158 (R7): an engineer where a supervisor is assigned to them, the same rule as bootstrap's `verifier`; since
    # P159 also an engineer who leads a team of their own.
    return bool(site_ids(user, 'Supervisor')) or engineer_anywhere(user) or bool(
        member_site_ids(user, 'Verifier') and frappe.db.exists('Field Worker Assignment', {'supervisor': user}))


def _attestation_config():
    conf = face_service.config().get('attestation') or {}
    digests = conf.get('signing_cert_sha256') or []
    if isinstance(digests, str):
        digests = [digests]
    package = str(conf.get('package') or '').strip()
    if not package or not digests:
        refuse('Field attendance phones cannot be checked yet: the app’s identity is not configured on this site.',
               'attestation_not_configured')
    patch = conf.get('minimum_patch_level')
    return {'package': package, 'signing_cert_sha256': set(digests),
            'minimum_security': conf.get('minimum_security') or 'TrustedEnvironment',
            'minimum_patch_level': int(patch) if patch else None}


def _device_id(device_id):
    if not isinstance(device_id, str) or not DEVICE_ID.fullmatch(device_id):
        refuse('The phone’s install identifier is not valid.', 'phone_not_registered')
    return device_id


def _challenge_key(user, device_id):
    return f'custom_hr:face-challenge:{hashlib.sha256(f"{user}|{device_id}".encode()).hexdigest()}'


def challenge(device_id):
    """A one-time challenge for the attestation key, valid CHALLENGE_SECONDS and used once."""
    user = require_user()
    device_id = _device_id(device_id)
    if not needs_face_part(user):
        refuse('Your role does not use face attendance.', 'face_part_not_granted', frappe.PermissionError)
    value = secrets.token_bytes(32)
    frappe.cache.set_value(_challenge_key(user, device_id), face_crypto.b64(value), expires_in_sec=CHALLENGE_SECONDS)
    return {'challenge': face_crypto.b64(value), 'expires_in_s': CHALLENGE_SECONDS}


def _take_challenge(user, device_id):
    key = _challenge_key(user, device_id)
    value, left = frappe.cache.get_value(key), frappe.cache.ttl(frappe.cache.make_key(key))
    frappe.cache.delete_value(key)  # used once, whatever the outcome
    if not value:
        refuse('The check expired. Start the phone check again.', 'challenge_expired')
    taken = time.monotonic()

    def restore():
        """After any failure without a code (`request_log.give_back`): for the rest of its own time, and never over a
        newer challenge (`nx`: one step; pickled as `set_value` does, which has no `nx`)."""
        rest = int(left - (time.monotonic() - taken))
        if rest > 0:
            frappe.cache.set(frappe.cache.make_key(key), pickle.dumps(value), ex=rest, nx=True)
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.give_back(restore)
    return face_crypto.unb64(value)


def _chain(chain):
    if isinstance(chain, str):
        try:
            chain = json.loads(chain)
        except ValueError:
            chain = None
    if not isinstance(chain, list) or not 1 <= len(chain) <= MAX_CHAIN:
        refuse('Send the key’s certificate chain, leaf first.', 'phone_not_attested')
    out = []
    for item in chain:
        try:
            raw = face_crypto.unb64(item) if isinstance(item, str) else None
        except ValueError:
            raw = None
        if not raw or len(raw) > MAX_CERT_BYTES:
            refuse('A certificate of the chain is not valid.', 'phone_not_attested')
        out.append(raw)
    return out


def revocation_list():
    """The last good daily download of Google's revocation list: {"fetched_at", "serials"}, or None."""
    path = frappe.get_site_path('private', STATUS_FILE)
    try:
        with open(path, encoding='utf-8') as handle:
            stored = json.load(handle)
        return {'fetched_at': get_datetime(stored['fetched_at']), 'serials': set(stored.get('serials') or [])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def current_revocations(limits=None):
    """The revoked serials, only from a list no older than the setting (review of #218: never fail open). None when
    there is no list or it is too old; the admin is alerted then."""
    limits = limits or face_service.all_rules()
    listing = revocation_list()
    fresh = face_offline.list_fresh(listing and listing['fetched_at'], now_datetime(),
                                    limits['attestation_list_max_days'])
    if not fresh:
        alert('attestation-list-stale', 'Phone revocation list missing or too old',
              'Google’s list of revoked phone keys could not be refreshed for longer than the setting allows. No '
              'field attendance phone can be registered until it is. Check the ERP’s outbound access to the list.')
        return None
    return listing['serials']


def alert(key, title, detail, severity='warning', state='open'):
    """An entry in the admin alert inbox (no secrets, no face data); `state` 'resolved' closes it."""
    try:
        from erpnext_drive_integrations.admin_alerts import api as alerts
        if alerts.enabled():
            alerts.upsert('custom_hr', alerts.validate({'key': key, 'severity': severity, 'title': title,
                                                         'detail': detail, 'state': state}))
    except Exception:
        frappe.log_error(title=f'Admin alert not raised: {title}')


def refresh_revocations():
    """Daily: fetch Google's attestation status list; keep the last good copy when the fetch fails (its age is in the
    file). A deployment may point `custom_hr_face` -> `attestation` -> `status_url` elsewhere (a mirror)."""
    from erpnext_drive_integrations.custom_hr import attestation
    url = (face_service.config().get('attestation') or {}).get('status_url') or STATUS_URL
    try:
        import requests
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        serials = attestation.revocation_serials(response.json())
    except Exception:
        frappe.log_error(title='Attestation revocation list not refreshed')
        current_revocations()  # alerts the admin once the last good copy is too old
        return False
    path = frappe.get_site_path('private', STATUS_FILE)
    with open(path + '.tmp', 'w', encoding='utf-8') as handle:
        json.dump({'fetched_at': str(now_datetime()), 'url': url, 'serials': sorted(serials)}, handle)
    os.replace(path + '.tmp', path)
    alert('attestation-list-stale', 'Phone revocation list missing or too old', 'Refreshed again.', state='resolved')
    return True


def chain_serials(certificates):
    """The serial numbers of an attestation chain, as attestation.verify compares them (lowercase hex)."""
    from cryptography import x509
    from erpnext_drive_integrations.custom_hr import attestation
    return sorted(attestation._serial_hex(x509.load_der_x509_certificate(bytes(c)).serial_number) for c in certificates)


def revoked_for(user=None, key_sha256=None):
    """A phone of this person, or with this key, whose face part was removed and not lifted (review of #218: a
    removal applies to the person and the attested key, not to one install ID). A removal because the person's role
    ended is not one: it needs no lifting."""
    if user and frappe.db.exists(PHONE, {'user': user, 'state': 'Revoked', 'revoked_kind': 'manual',
                                          'revocation_lifted': 0}):
        return True
    return bool(key_sha256 and frappe.db.exists(PHONE, {'key_sha256': key_sha256, 'state': 'Revoked',
                                                          'revocation_lifted': 0}))


def _phone(user, device_id):
    name = frappe.db.get_value(PHONE, {'user': user, 'device_id': device_id}, 'name')
    return frappe.get_doc(PHONE, name) if name else None


def _save(doc):
    doc.flags.field_service = True
    return doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)


NO_RECORD = 'none'


def record_refused(user, device_id, attested_at, values, seen=NO_RECORD):
    """Background job: the phone's record says it was refused, with the check's result, for the admin (P135).

    `seen` is the record's `modified` when the refused call read it (`none`: there was no record). The job writes only
    when the record is still exactly as the call saw it: anything that changed it since (a registration that
    succeeded, HR's revocation or lift) wins, and the job leaves it alone. A revoked record is never touched: the
    revocation stays the admin's (P157 re-review)."""
    doc = _phone(user, device_id)
    if doc is None:
        if seen != NO_RECORD:
            return  # the record the call saw is gone: nothing to note
    elif seen == NO_RECORD or str(doc.get('modified')) != str(seen) or doc.get('state') == 'Revoked':
        return
    doc = doc or frappe.get_doc(dict(doctype=PHONE, user=user, device_id=device_id))
    doc.update(dict(values, state='Refused', face_granted=0, public_key='', key_kind=None, key_sha256=None,
                    attested_at=attested_at, last_contact=attested_at))
    _save(doc)


def register(device_id, chain):
    """Register this phone for the face part with its key's attestation chain (leaf first, Base64 DER each)."""
    user = require_user()
    device_id = _device_id(device_id)
    if not needs_face_part(user):
        refuse('Your role does not use face attendance.', 'face_part_not_granted', frappe.PermissionError)
    if revoked_for(user=user):
        refuse('Your phone’s face part was removed. HR or the admin must lift that first.', 'phone_revoked',
               frappe.PermissionError)
    certificates = _chain(chain)
    value = _take_challenge(user, device_id)
    if test_stand_in_for(user):
        return _register_stand_in(user, device_id, certificates)
    config = _attestation_config()
    revoked = current_revocations()
    if revoked is None:
        refuse('Phones cannot be checked now: the list of revoked phone keys is missing or too old. The admin is '
               'told; try again later.', 'attestation_list_stale')
    from erpnext_drive_integrations.custom_hr import attestation
    try:
        verdict = attestation.verify(certificates, challenge=value, revoked=revoked, **config)
    except ValueError:  # a mistake in the configuration, not a phone to refuse
        frappe.log_error(title='Face phone attestation: configuration refused')
        refuse('Field attendance phones cannot be checked: the app’s identity is configured wrongly on this site.',
               'attestation_not_configured')
    doc = _phone(user, device_id) or frappe.get_doc(dict(doctype=PHONE, user=user, device_id=device_id))
    if doc.get('state') == 'Revoked' and not doc.get('revocation_lifted'):
        refuse('This phone’s face part was removed. HR or the admin must lift that first.', 'phone_revoked',
               frappe.PermissionError)
    doc.update(dict(attestation_code=verdict.code, security_level=verdict.security_level,
                    verified_boot_state=verdict.verified_boot_state, device_locked=1 if verdict.device_locked else 0,
                    os_patch_level=verdict.os_patch_level, package=verdict.package, attested_at=now_datetime(),
                    last_contact=now_datetime()))
    receivable, why = (face_crypto.key_can_receive(certificates[0]) if verdict.ok else (False, None))
    kind = None
    if verdict.ok and receivable:
        try:
            kind = face_crypto.key_kind(verdict.public_key_der)
        except face_crypto.KeyUnsupported as error:
            receivable, why = False, str(error)
    if not (verdict.ok and receivable):
        code = verdict.code if not verdict.ok else 'key_unsupported'
        # The refusal stays on the phone's record for the admin, although the call fails. It is written by a
        # background job queued now (not after a commit), never by a commit inside this request: a commit here would
        # also commit the request ID's row (request_log.once) without its answer, and every resend would then wait
        # for an answer that never comes (P157 review).
        frappe.enqueue('erpnext_drive_integrations.custom_hr.face_phone.record_refused', queue='short',
                       enqueue_after_commit=False, user=user, device_id=device_id, attested_at=str(doc.attested_at),
                       seen=NO_RECORD if doc.is_new() else str(doc.modified),
                       values=dict(attestation_code=code, security_level=verdict.security_level,
                                   verified_boot_state=verdict.verified_boot_state,
                                   device_locked=1 if verdict.device_locked else 0,
                                   os_patch_level=verdict.os_patch_level, package=verdict.package))
        frappe.local.response['attestation_code'] = code
        if verdict.ok:
            refuse(f'This phone’s key cannot receive face data ({why}). Update the app.', 'phone_key_unsupported')
        _final_if(code)
        refuse('This phone did not pass the hardware check (a locked, unmodified phone running our app is needed). '
               'It gets no face data.', 'phone_not_attested')
    key_sha256 = hashlib.sha256(verdict.public_key_der).hexdigest()
    if revoked_for(key_sha256=key_sha256):
        refuse('This phone’s face part was removed. HR or the admin must lift that first.', 'phone_revoked',
               frappe.PermissionError)
    doc.update(dict(state='Active', face_granted=1, public_key=face_crypto.b64(verdict.public_key_der), key_kind=kind,
                    key_sha256=key_sha256, chain_serials=json.dumps(chain_serials(certificates)), revoked_at=None,
                    revoked_by=None, revoked_reason=None, revoked_kind=None, revocation_lifted=0))
    _save(doc)
    return {'phone': doc.name, **answer_state(doc)}


def fresh_state(device_id):
    """The phone's state, limits, clock and restore marker now, for a repeated answer (P157 review): a resend must
    not tell a phone it may keep face data that was taken away since, nor give it old limits. The face part's version
    too, which `face_sync` answers. Nothing when the phone has no record."""
    from erpnext_drive_integrations.custom_hr.access import require_user
    doc = _phone(require_user(), _device_id(device_id))
    return dict(answer_state(doc), version=current_version()) if doc else {}


def answer_state(doc, limits=None):
    limits = limits or face_service.all_rules()
    granted = doc.state == 'Active' and bool(doc.face_granted)
    state = face_offline.phone_state(granted, doc.state == 'Revoked', doc.last_contact, now_datetime(), limits)
    # P158: the clock in UTC with the site's time zone, and the restore marker, as bootstrap answers them.
    state.update(handshake.clock(), data_epoch=handshake.data_epoch())
    # P141: the number of the settings in force, as bootstrap answers it; a different one tells the phone to read
    # bootstrap's settings again.
    from erpnext_drive_integrations.custom_hr import app_settings
    state['settings_version'] = app_settings.settings_version()
    return {'phone_state': state, 'limits': face_offline.phone_limits(limits)}


def contact(device_id, user=None, sync=False):
    """The phone of this person, on any contact: last contact noted; the face part taken away when the role ended.
    Returns the phone record (possibly not allowed any more: see `allowed`)."""
    user = user or require_user()
    device_id = _device_id(device_id)
    doc = _phone(user, device_id)
    if not doc:
        refuse('Register this phone for face attendance first.', 'phone_not_registered')
    if stand_in_phone(doc) and doc.state == 'Active' and not test_stand_in_for(user):
        end_stand_in(doc.name)  # P144: a made-up phone keeps nothing once the run is over
        doc.update(dict(state='Revoked', face_granted=0, revoked_kind='attestation', revoked_reason=STAND_IN_GONE))
    values = {'last_contact': now_datetime()}
    if sync:
        values['last_sync'] = now_datetime()
    if doc.state == 'Active' and doc.face_granted and not needs_face_part(user):
        values.update(face_granted=0, revoked_at=now_datetime(), revoked_reason=ROLE_GONE)
    frappe.db.set_value(PHONE, doc.name, values, update_modified=False)
    doc.update(values)
    return doc


def allowed(doc):
    if stand_in_phone(doc) and not test_stand_in_for(doc.get('user')):
        return False
    return doc.state == 'Active' and bool(doc.face_granted)


def role_withdrawn(doc):
    """The phone is still good, but its person's role no longer uses face attendance (removed from their sites, or a
    project manager now; owner, 1 December 2026, G4): its last sync may still bring the captures it took before
    (`revoked_at`), which go to the project manager; it gets no face data and wipes."""
    return (doc.state == 'Active' and not doc.face_granted and doc.get('revoked_reason') == ROLE_GONE
            and bool(doc.get('revoked_at')))


MARKS_FINAL = 'marks_final'
# TM-W1: the hardware check's verdicts that this phone can never turn around (an unlocked or modified phone, no
# hardware key, a revoked key). Not: not_yet_valid, expired, patch_level (a clock or an update mends them),
# untrusted_root, package_mismatch, signature_mismatch, challenge_mismatch (the app or the site's settings mend them).
FINAL_CODES = frozenset({'device_unlocked', 'boot_state', 'root_of_trust_missing', 'security_level', 'revoked'})


def _final_if(code):
    """TM-W1 (10 December 2026): `marks_final: true` beside a `phone_not_attested` whose verdict is in FINAL_CODES:
    the team marks this phone keeps will never be accepted from it, so the app tells the supervisor at once to mark
    another way. Every other refusal (a removal HR can lift, a role that can come back, a busy server) may pass later."""
    response = getattr(getattr(frappe, 'local', None), 'response', None)
    if code in FINAL_CODES and isinstance(response, dict):
        response[MARKS_FINAL] = True


def require_allowed(doc):
    if stand_in_phone(doc) and not test_stand_in_for(doc.get('user')):
        refuse('This phone’s face part was removed. It deletes its face data now.', 'phone_revoked',
               frappe.PermissionError)
    if doc.state == 'Revoked':
        refuse('This phone’s face part was removed. It deletes its face data now.', 'phone_revoked',
               frappe.PermissionError)
    if doc.state != 'Active':
        if doc.state == 'Refused':
            _final_if(doc.get('attestation_code'))
        refuse('This phone did not pass the hardware check. It gets no face data.', 'phone_not_attested',
               frappe.PermissionError)
    if not doc.face_granted:
        refuse('Your role no longer uses face attendance. The phone deletes its face data now.',
               'face_part_not_granted', frappe.PermissionError)


def status(device_id):
    """What the phone should do now (keep, stop marking, wipe), on its every contact. Works while face attendance
    is switched off too, so a phone can always learn that it must wipe."""
    doc = contact(device_id)
    return answer_state(doc)


def revoke(name, reason):
    """Take the face part away from one phone (a lost or stolen phone; an HR manager or the admin). The phone wipes at its next contact and after the days without contact in any case."""
    user = require_user()
    if not (is_manager(user) or 'HR Manager' in frappe.get_roles(user)):
        refuse('Only HR or the admin can remove a phone’s face part.', 'not_allowed',
               frappe.PermissionError)
    reason = str(reason or '').strip()
    if not 3 <= len(reason) <= 300:
        refuse('Say why the phone’s face part is removed (3 to 300 characters).', 'refused')
    doc = frappe.get_doc(PHONE, name)
    doc.update(dict(state='Revoked', face_granted=0, revoked_at=now_datetime(), revoked_by=user, revoked_reason=reason,
                    revoked_kind='manual', revocation_lifted=0))
    _save(doc)
    return {'phone': doc.name, 'state': doc.state}


def lift(name, reason):
    """Lift a removal (an HR manager or the admin, with a reason; kept in the record's version history), so
    the person, or a phone with that key, may register again. The phone itself stays removed until it registers
    again with a new challenge."""
    user = require_user()
    if not (is_manager(user) or 'HR Manager' in frappe.get_roles(user)):
        refuse('Only HR or the admin can lift a phone’s removal.', 'not_allowed',
               frappe.PermissionError)
    reason = str(reason or '').strip()
    if not 10 <= len(reason) <= 300:
        refuse('Say why the removal is lifted (10 to 300 characters).', 'lift_reason')
    doc = frappe.get_doc(PHONE, name)
    if doc.state != 'Revoked' or doc.get('revocation_lifted'):
        refuse('This phone’s face part is not removed.', 'refused')
    doc.update(dict(revocation_lifted=1, lifted_by=user, lifted_at=now_datetime(), lift_reason=reason))
    _save(doc)
    return {'phone': doc.name, 'state': doc.state, 'lifted': True}


def sweep():
    """Daily: phones whose person no longer needs the face part lose it, and every active phone's attestation chain is
    checked again against Google's current revocation list: a revoked key is removed (the phone wipes at its next
    contact). With no current list, the admin is alerted (current_revocations)."""
    if not test_stand_in_on():
        end_stand_in_phones()  # P144: outside a load run no made-up phone keeps its face part
    revoked = current_revocations()
    for row in frappe.get_all(PHONE, filters={'state': 'Active'}, fields=['name', 'user', 'face_granted',
                                                                       'chain_serials'], limit=5000):
        if revoked and set(json.loads(row.chain_serials or '[]')) & revoked:
            frappe.db.set_value(PHONE, row.name, {'state': 'Revoked', 'face_granted': 0, 'revoked_at': now_datetime(),
                                                  'revoked_kind': 'attestation', 'revocation_lifted': 0,
                                                  'revoked_reason': 'Google revoked the phone’s attestation key.'},
                                update_modified=False)
            continue
        if row.face_granted and (not frappe.db.get_value('User', row.user, 'enabled') or not needs_face_part(row.user)):
            frappe.db.set_value(PHONE, row.name, {'face_granted': 0, 'revoked_at': now_datetime(),
                                                  'revoked_reason': ROLE_GONE},
                                update_modified=False)


# ---------- the face download ----------

CHANGES_KEPT_DAYS = 180


def prune_changes():
    """Daily: versions older than 180 days are removed; a phone that holds an older version gets everything again
    (`full`), so nothing it should delete is missed."""
    from frappe.utils import add_days
    frappe.db.delete(CHANGE, {'changed_at': ['<', add_days(now_datetime(), -CHANGES_KEPT_DAYS)]})


def current_version():
    return int(frappe.db.sql('SELECT IFNULL(MAX(name), 0) FROM `tabField Face Change`')[0][0] or 0)


def oldest_version():
    return int(frappe.db.sql('SELECT IFNULL(MIN(name), 0) FROM `tabField Face Change`')[0][0] or 0)


def _number(value, what):
    if value in (None, ''):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        refuse(f'The {what} is not valid.', 'refused')
    if number < 0:
        refuse(f'The {what} is not valid.', 'refused')
    return number


def phone_scope(user):
    """The workers whose faces this person's phone holds (owner, 1 December 2026, "as recommended"; P159): None for
    the admin and the HR Head, who cover every project (every registered face); otherwise the workers in a team at
    the sites (and those sites' projects) where the person is a supervisor, an engineer (a team lead too) or the HR
    Exec. An empty set: no site, no faces."""
    from erpnext_drive_integrations.custom_hr import teams
    if is_manager(user) or teams.is_hr_head(user):
        return None
    sites = set(member_site_ids(user, 'Supervisor')) | set(member_site_ids(user, 'Verifier')) | set(
        teams.hr_exec_sites(user))
    everywhere = set()
    for site in sites:
        everywhere |= set(face_service.project_sites(site))
    if not everywhere:
        return set()
    return set(frappe.get_all('Field Worker Assignment', filters={'site': ['in', sorted(everywhere)]},
                              pluck='employee', limit=100000))


def scope_mark(scope):
    """A short fixed mark of a phone's scope, kept on its record: when it changes (a site added or removed, a worker
    moved), the next face download is a full one, so faces outside the new scope are dropped from the phone."""
    if scope is None:
        return 'all'
    return hashlib.sha256('\n'.join(sorted(scope)).encode()).hexdigest()[:32]


def download(device_id, since=None, after=None, version=None):
    """One page of the face download for this phone. First page: `since` = the version the phone holds (none or 0 for
    everything). Next pages: the same `since`, `version` from the first answer and `after` = its `next`. Since P159 the
    phone holds only the faces of its person's sites (`phone_scope`); a change of that scope makes the download full,
    and `full` means the phone drops every worker not in it."""
    user = require_user()
    doc = contact(device_id, user)
    limits = face_service.all_rules()
    state = answer_state(doc, limits)
    if not allowed(doc):
        return {**state, 'envelope': None}  # nothing for a phone that must wipe
    since, version = _number(since, 'version the phone holds'), _number(version, 'download version')
    after = str(after or '') or None
    current = current_version()
    target = version if (version is not None and after) else current
    if target > current:
        refuse('The download version is not valid. Start the download again.', 'refused')
    scope = phone_scope(user)
    mark = scope_mark(scope)
    full = (not since or since > current or since < oldest_version() - 1
            or (doc.get('face_scope') or '') != mark)  # P159: another scope, so everything again
    model_id = str(face_service.engine().model_id)
    deletions = []
    stand_in = stand_in_phone(doc)
    # P144: a made-up phone pages through made-up workers only, so neither a face nor a cursor names a real person
    made_up_ids = made_up_employee_ids() if stand_in else None
    if full:
        filters = [['model_id', '=', model_id], ['templates', 'is', 'set']]
        if after:
            filters.append(['name', '>', after])
        # P159 (faces of the person's own sites) and P144 (a made-up phone: made-up workers only), both applied
        # before paging, so neither a face nor a cursor falls outside what this phone may hold
        allowed_ids = scope if made_up_ids is None else (
            set(made_up_ids) if scope is None else set(scope) & set(made_up_ids))
        if allowed_ids is not None:
            filters.append(['name', 'in', sorted(allowed_ids) or ['']])
        page = frappe.get_all(face_service.ENROLMENT, filters=filters, pluck='name', order_by='name asc', limit=PAGE)
    else:
        touched = sorted(set(frappe.get_all(CHANGE, filters=[['name', '>', since], ['name', '<=', target]],
                                            pluck='employee', limit=100000)))
        if made_up_ids is not None:
            touched = [e for e in touched if e in made_up_ids]
        live = set(face_service.active_templates(model_id, employees=touched)) if touched else set()
        if scope is not None:
            live &= scope  # P159: only the faces of the person's sites
        if not after:
            deletions = [e for e in touched if e not in live]  # deletions first, on the first page
        page = [e for e in sorted(live) if not after or e > after][:PAGE]
    following = page[-1] if len(page) == PAGE else None
    workers = face_service.active_templates(model_id, employees=page) if page else {}
    names = sorted(workers)
    if scope is not None:  # P159: kept as a second guard
        names = [e for e in names if e in scope]
    if made_up_ids is not None:  # P144: kept as a second guard
        names, deletions = [e for e in names if e in made_up_ids], [e for e in deletions if e in made_up_ids]
    payload = {'version': target, 'since': since, 'full': full, 'model_id': model_id, 'deletions': deletions,
               'workers': [{'employee': e, 'employee_name': workers[e]['employee_name'],
                            'registration': [face_crypto.pack_template(t) for t in workers[e]['registration']],
                            'adaptive': [face_crypto.pack_template(t) for t in workers[e]['adaptive']]}
                           for e in names],
               'standing': (standing_list(limits, made_up_only=stand_in) if not after else None), 'after': after,
               'next': following}
    aad = f'{face_crypto.FORMAT}|{doc.name}|{target}|{after or ""}'.encode()
    try:
        envelope = face_crypto.seal(json.dumps(payload, separators=(',', ':')).encode(),
                                    face_crypto.unb64(doc.public_key), aad)
    except face_crypto.KeyUnsupported:
        refuse('This phone’s key cannot receive face data. Register the phone again.', 'phone_key_unsupported')
    if following is None:  # the last page: this version is now delivered (the call is a POST, review of #218)
        frappe.db.set_value(PHONE, doc.name, {'face_version': target, 'face_scope': mark}, update_modified=False)
    return {**state, 'version': target, 'full': full, 'next': following, 'model_id': model_id, 'envelope': envelope,
            'workers': len(names), 'deletions': len(deletions)}


def made_up_employee_ids():
    """Every made-up worker: their own login is a made-up account of the seed's domain, or load_test made them (its
    employee number). Used for a stand-in phone (P144), which receives these and nobody else."""
    ids = set(frappe.get_all('Employee', filters={'user_id': ['like', f'%@{QA_DOMAIN}']}, pluck='name', limit=100000))
    ids |= set(frappe.get_all('Employee', filters={'employee_number': ['like', f'{LOAD_WORKER_NUMBER}%']},
                              pluck='name', limit=100000))
    return {name for name in ids if name}


def made_up_workers(employees):
    """The made-up workers among these."""
    return set(employees) & made_up_employee_ids() if employees else set()


def standing_list(limits, made_up_only=False):
    """Where each worker with failed attempts, a request or a pick block stands, for the phone's list ("Must
    re-register", the greyed button, the pick block). For a stand-in phone, made-up workers only."""
    from erpnext_drive_integrations.custom_hr import face_attempts
    out = []
    workers = face_attempts.recent_workers(limits)
    if made_up_only:
        keep = made_up_workers(workers)
        workers = [e for e in workers if e in keep]
    for employee in workers:
        item = face_attempts.standing(employee, limits)
        if item['attempts'] or item['pick_blocked'] or item['reregistration_requested'] or item['picks']:
            out.append(item)
    return out


# ---------- the add-on files and the voice file ----------

def _addon_root():
    """The site's private folder `face-addon/` (`sites/<site>/private/face-addon`). A deployment mounts the files
    there read-only, or places them there; nginx serves them by X-Accel-Redirect after the check below."""
    return frappe.get_site_path('private', ADDON_FOLDER)


def _sha256(path):
    stat = os.stat(path)
    key = f'custom_hr:face-addon:{hashlib.sha256(path.encode()).hexdigest()}:{stat.st_size}:{stat.st_mtime_ns}'
    cached = frappe.cache.get_value(key)
    if cached:
        return cached
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    value = digest.hexdigest()
    frappe.cache.set_value(key, value, expires_in_sec=30 * 24 * 3600)
    return value


def manifest_entries(root, read_json=None):
    """The files listed in `manifest.json` (written by tools/fetch_face_addon.py from deployment/face-models.json)
    that exist and match their listed SHA-256; a file without a checksum, or one that does not match, is left out
    (and a mismatch logged)."""
    try:
        with open(os.path.join(root, 'manifest.json'), encoding='utf-8') as handle:
            listed = (read_json or json.load)(handle)
    except (OSError, ValueError):
        return []
    entries = []
    for item in (listed.get('files') if isinstance(listed, dict) else None) or []:
        name = str(item.get('name') or '') if isinstance(item, dict) else ''
        kind = item.get('kind') if isinstance(item, dict) else None
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', name) or name == 'manifest.json' or kind not in ADDON_KINDS:
            continue
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            continue
        digest = _sha256(path)
        expected = str(item.get('sha256') or '').lower()
        if expected != digest:
            frappe.log_error(title='Face add-on file does not match its checksum', message=name)
            continue
        entries.append({'name': name, 'kind': kind, 'version': str(item.get('version') or ''),
                        'size': os.path.getsize(path), 'sha256': digest,
                        'required': bool(item.get('required', kind == 'face'))})
    return entries


def may_have(user, kind):
    """The voice files and the licence notices are for anyone signed in; the face part's files only for the people
    who need the face part, and (P349) for a person offered the own-face hint: the public model files only."""
    return kind in ('voice', 'notice') or face_files_for(user)


def face_files_for(user):
    from erpnext_drive_integrations.custom_hr import own_face
    return needs_face_part(user) or own_face.wants_files(user)


def addon_manifest():
    user = require_user()
    entries = [e for e in manifest_entries(_addon_root()) if may_have(user, e['kind'])]
    return {'files': entries, 'face_part': face_files_for(user)}


def addon_file(name):
    """One add-on file, read-only, for whoever may have it (a range request continues a broken download)."""
    user = require_user()
    entry = next((e for e in manifest_entries(_addon_root()) if e['name'] == name), None)
    if not entry or not may_have(user, entry['kind']):
        refuse('This file is not available.', 'file_not_found', frappe.DoesNotExistError)
    from frappe.utils.response import send_private_file
    return send_private_file(f'{ADDON_FOLDER}/{entry["name"]}')
