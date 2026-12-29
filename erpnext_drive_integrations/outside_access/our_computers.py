"""Outside readers on our own computers (P415): a thin client or our Windows client, with the passkey in the person's phone.

The sign-in service sees only the address of a gate, so it cannot tell one of our computers from another. This does: the computer signs a word of the ERP's with
the key it was approved with, as it does for the staff (`thinclient_sessions/ticket_proof.py`, `portal/browser_block.py`). That is asked

1. **the first time**: the page `/outside-office` checks the computer and the code from the mail (`enter`), and only then asks the sign-in service for a link. It
   works through a gate only and lives a quarter of an hour; there the phone's passkey is made;
2. **at every sign-in**: `browser_key.prove`.

**Wrong codes are counted by computer.** After five in a quarter of an hour that computer waits, and the administrators are told. The code itself stays good: nobody can use up
somebody else's. Fifty wrong ones in a day on all computers together are told too, so that slow trying from many of them is seen; a wrong code names nobody, so they cannot
be counted by person. A code has ten signs of 31, so trying them out leads nowhere. Written with AI assistance (Claude).
"""
import json

import frappe
from frappe.rate_limiter import rate_limit

from erpnext_drive_integrations.outside_access import browser_key, guards, readers, texts

WORD = 'outside-office'                 # the kind in private_network/once.py
TRIES, PAUSE = 5, 900
MANY, DAY = 50, 86400                  # wrong ones on all computers together


def _said(computer):
    """What the page brings of the computer: an object, also as text (a form sends it so)."""
    if isinstance(computer, str) and len(computer) <= 4000:
        try:
            computer = json.loads(computer)
        except ValueError:
            return {}
    return computer if isinstance(computer, dict) else {}


def proven(challenge, computer):
    """(its name, 'thin-client' or 'windows-client') of the approved computer that signed this word, or None."""
    from erpnext_drive_integrations.portal import browser_block
    from erpnext_drive_integrations.private_network import client_renewal, thinclient_keys
    from erpnext_drive_integrations.thinclient_sessions import rules, ticket_proof
    said = _said(computer)
    if 'machine_key' in said:
        name = browser_block.proven(challenge, said['machine_key'], said.get('name'), said.get('signature'))
        return (name, browser_block.WINDOWS) if name else None
    origin, session, device, was = client_renewal.site_origin(), said.get('session_id'), said.get('device'), said.get('was') or ''
    try:
        rules.check_request('work', session, device)
    except rules.Refused:
        return None
    if not origin or was and not (isinstance(was, str) and rules.DEVICE.match(was)):
        return None
    signed = thinclient_keys.signer(said.get('key'), said.get('signature'), ticket_proof.message(origin, challenge, session, device, 'work', was), device)
    return (device, browser_block.THIN) if signed else None


def unproven(computer):
    """Why not: no computer of ours, our Windows client, or a thin client."""
    said = _said(computer)
    return 'outside_only_office' if not said else 'outside_pc' if 'machine_key' in said else 'outside_thin'


# ---------- the first time ----------

@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=3600)         # all computers behind one gate have one address
def word():
    """One word for this computer to sign; good for two minutes and once."""
    from erpnext_drive_integrations.private_network import once
    return {'word': once.keep(WORD, {'for': WORD})}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@rate_limit(limit=600, seconds=3600)
def enter(word=None, code=None, computer=None):
    """The code from the mail, on a proven computer: the address where the phone's passkey is made. Nothing is said about whose code it is. The code stays good
    until that passkey signed in, so whoever's phone did not work the first time types it again."""
    from erpnext_drive_integrations.private_network import once
    if not once.take(WORD, word):
        guards.refuse('outside_failed')
    ours = proven(word, computer)
    if not ours:
        guards.refuse(unproven(computer))
    slot = _slot(ours[0])
    if not slot:
        guards.refuse('outside_code_pause')
    typed = ''.join(sign for sign in str(code or '')[:40].upper() if sign.isalnum())
    row = browser_key._row({'code': browser_key.code_hash(typed)}) if len(typed) == browser_key.LENGTH and set(typed) <= set(browser_key.SIGNS) else None
    if not row:
        _wrong(ours[0])
    frappe.cache.delete_value(slot)             # a right one is not counted
    from erpnext_drive_integrations.outside_access import service
    if int(row['code_until'] or 0) <= readers.clock() or 'office' not in (service._next(row['user']) or {'ways': ()})['ways']:
        guards.refuse('outside_code_over')
    try:
        return {'url': service._signin().invite(row['user'], 'office')}
    except Exception as error:  # noqa: BLE001 - the link itself is written nowhere
        if getattr(error, 'code', None) == 'has_key':
            guards.refuse('outside_code_over')
        frappe.log_error(title='P415: the sign-in service made no link for a computer of ours')
        guards.refuse('signin_service_unavailable')


def _slot(name):
    """One of this computer's five tries, taken before the code is looked at, so that many at once get no more; None: it waits."""
    for number in range(TRIES):
        key = f'p415:code:{name}:{number}'
        if frappe.cache.set(frappe.cache.make_key(key), 1, nx=True, ex=PAUSE):
            return key
    return None


def _wrong(name):
    from erpnext_drive_integrations.custom_hr import app_settings
    key = frappe.cache.make_key('p415:code:all')
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, DAY)
    if count % MANY == 0:
        app_settings.alert(key='outside-code-many', title='Many wrong codes on the computers in the office', severity='warning',
                           detail=f'{count} wrong codes for people from outside within a day, on all computers together. The last one: {name}.')
        frappe.db.commit()
    left = _slot(name)
    if left:
        frappe.cache.delete_value(left)         # only asked whether there is one
        guards.refuse('outside_code_wrong')
    app_settings.alert(key=f'outside-code:{name}', title='Wrong codes on a computer in the office', severity='warning',
                       detail=f'{name}: {TRIES} wrong codes for people from outside. It takes no code for {PAUSE // 60} minutes. No code was used up.')
    frappe.db.commit()
    guards.refuse('outside_code_pause')
