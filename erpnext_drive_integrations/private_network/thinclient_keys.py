"""The signing key of an approved thin client (P394): with it the thin client proves, for each session, that the ERP's ticket
goes to it and not to some browser of a signed-in person (`thinclient_sessions/api.py`).

The thin client makes the key (as `client_renewal.signed` checks it: Ed25519). Its public half is kept here ("Thin Client
Key") only on one of two grounds:

* TPM: the start proved itself with an administrator-approved TPM and a released start (`tpm.prove`); the key is bound into
  the quote (`tpm_proof.nonce`), so nobody can put another in its place. It lasts `thinclient_key_days`; each start, and
  each later proof, brings it anew;
* Approval, for a PC without a TPM or whose TPM did not prove this start: the key came with every message of the waiting
  request the administrator approved by its code (`waiting.announce`). It lasts as long as that approval; a later good
  proof replaces it, the start's first failed one ends it (`after_failure`).

Removing or expiring the thin client on the Devices page deletes its keys (`forget`). Written with AI assistance (Claude).
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import thinclient_approval as rules

RECORD = 'Thin Client Key'
TPM, APPROVAL = 'TPM', 'Approval'
FAILED = 'thinclient-key-failed:'     # + a session key whose TPM proof was refused; one day, longer than a request waits


def _now():
    from frappe.utils import now_datetime
    return now_datetime()


def well_formed(key):
    return isinstance(key, str) and bool(rules.THIN_KEY.fullmatch(key))


def remember(node_name, machine_key, key, proof, until, after_failure=0):
    """This thin client's key from now on; an older one of the same private-network identity goes. Never stops what it
    follows: without a key the thin client only has no proof."""
    try:
        if not well_formed(key):
            return
        for row in frappe.get_all(RECORD, filters={'node_name': node_name, 'machine_key': machine_key}, pluck='name'):
            frappe.delete_doc(RECORD, row, ignore_permissions=True, force=True)
        if frappe.db.exists(RECORD, key):       # another thin client's: a copied stick; the first one keeps it
            return
        frappe.get_doc({'doctype': RECORD, 'public_key': key, 'node_name': node_name, 'machine_key': machine_key, 'proof': proof,
                        'after_failure': after_failure, 'valid_until': until, 'kept_on': _now()}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Thin client key: it was not kept')


def after_tpm(entry):
    """`tpm.prove`: an approved TPM and a start of ours, for this name."""
    if entry.get('session_key'):
        from erpnext_drive_integrations.custom_hr import app_settings
        remember(entry['name'], entry['machine_key'], entry['session_key'], TPM,
                 _now() + datetime.timedelta(days=int(app_settings.value('thinclient_key_days'))))


def after_approval(entry, result):
    """`waiting._approve`, for a thin client whose messages carried a key."""
    if entry.get('renew_key'):
        try:
            until = datetime.datetime.fromisoformat(str(result.get('until')))
        except ValueError:
            return      # an approval without an end gives no key without one
        remember(result['name'], entry['machine_key'], entry['renew_key'], APPROVAL, until.replace(tzinfo=None) + datetime.timedelta(days=1),
                 1 if frappe.cache.get_value(FAILED + entry['renew_key']) else 0)


def start_message(origin, challenge_id, machine_key, name, key):
    return '\n'.join(('tc-start-v1', origin, challenge_id, machine_key, name, key)).encode('utf-8')


def after_failure(entry, challenge_id, key_signature):
    """`tpm.prove` refused this start: an approval from before counts no more for its key. One given after a failure of this
    same start (a key is one start's) stays: the thin client tries again every few hours and the same failure is no news.
    A public half is no secret, so only its holder speaks for it: `key_signature` is this key's own over this challenge
    (used once), and the record must be of the same thin client. Without one (an older image) nothing changes here."""
    from erpnext_drive_integrations.private_network import client_renewal
    key, origin = (entry or {}).get('session_key'), client_renewal.site_origin()
    if not key or not origin or not client_renewal.signed(
            key, key_signature, start_message(origin, challenge_id, entry['machine_key'], entry['name'], key)):
        return
    if frappe.db.exists(RECORD, key):
        doc = frappe.get_doc(RECORD, key)
        if (doc.node_name, doc.machine_key) != (entry['name'], entry['machine_key']):
            return
        if doc.proof == APPROVAL and not doc.after_failure:
            frappe.delete_doc(RECORD, key, ignore_permissions=True, force=True)
    frappe.cache.set_value(FAILED + key, 1, expires_in_sec=86400)


def forget(node_name):
    """Its keys go; with a PC's also its desks', which run on it. A desk's own removal touches neither PC nor other desks."""
    desks = [] if rules.pc_of(node_name)[1] else [f'{node_name}-d{n}' for n in range(1, 10)]
    try:
        for name in (node_name, *desks):
            for row in frappe.get_all(RECORD, filters={'node_name': name}, pluck='name'):
                frappe.delete_doc(RECORD, row, ignore_permissions=True, force=True)
    except Exception:  # noqa: BLE001 - logged; the administrator can delete the row
        frappe.log_error(title='Thin client key: the key of a removed thin client was not deleted')


def signer(key, signature, text, device):
    """The ground (TPM or Approval) on which this key signed `text` for `device`, or None."""
    from erpnext_drive_integrations.private_network import client_renewal
    if not well_formed(key) or not frappe.db.exists(RECORD, key):
        return None
    doc = frappe.get_doc(RECORD, key)
    until = doc.valid_until if isinstance(doc.valid_until, datetime.datetime) else datetime.datetime.fromisoformat(str(doc.valid_until))
    if until <= _now() or doc.node_name != device:     # a PC and each of its desks have their own; none signs for another
        return None
    return doc.proof if client_renewal.signed(doc.public_key, signature, text) else None
