"""A session's ticket goes to an approved thin client only (P394). The setting `thinclient_ticket_proof`:

* off (the default): as before, nothing is asked;
* watch: the Desk asks the thin client for its proof and the session's row says what it was ("TPM", "Approval" or "none");
  nobody is refused. An image that cannot prove itself yet shows as "none";
* on: a ticket without a proof is refused (`tc_not_proven`).

The proof: `challenge` gives this sign-in a random word for this one session, good for two minutes and once; the thin
client's helper signs it with the key the ERP knows it by (`private_network/thinclient_keys.py`). A ticket given before
stays good: the thin client's later events carry the ticket and are never asked. Written with AI assistance (Claude).
"""
import frappe

from erpnext_drive_integrations.thinclient_sessions import rules

SETTING = 'thinclient_ticket_proof'
KIND = 'thin-client-session'
NONE = 'none'


def mode():
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        return app_settings.value(SETTING)
    except Exception:  # noqa: BLE001 - a setting that cannot be read stops no thin client
        frappe.log_error(title='P394: the setting for the thin clients\' proof could not be read; it is off')
        return 'off'


def message(origin, challenge, session_id, device, profile, was=''):
    """was: the thin client's older name, whose settings count for it too (`rules.known_as`); empty when it has none."""
    return '\n'.join(('tc-session-v2', origin, challenge, session_id, device, profile, was)).encode('utf-8')


def _person():
    return {'user': frappe.session.user, 'sid': getattr(frappe.session, 'sid', None)}


@frappe.whitelist(methods=['POST'])
def challenge(session_id=None, device=None, profile=None):
    from erpnext_drive_integrations.private_network import once
    if frappe.session.user in (None, '', 'Guest') or mode() == 'off':
        return {'ok': False, 'code': 'not_needed'}
    try:
        rules.check_request(profile, session_id, device)
    except rules.Refused as exc:
        return {'ok': False, 'code': exc.code}
    return {'ok': True, 'challenge': once.keep(KIND, dict(_person(), session_id=session_id, device=device, profile=profile))}


def check(profile, session_id, device, word, key, signature, was=None):
    """What this request proves: "TPM", "Approval" or "none"; None while nothing is asked."""
    if mode() == 'off':
        return None
    from erpnext_drive_integrations.private_network import client_renewal, once, thinclient_keys
    kept, origin = once.take(KIND, word), client_renewal.site_origin()
    if not origin or kept != dict(_person(), session_id=session_id, device=device, profile=profile):
        return NONE
    if was not in (None, '') and not (isinstance(was, str) and rules.DEVICE.match(was)):
        return NONE
    return thinclient_keys.signer(key, signature, message(origin, word, session_id, device, profile, was or ''), device) or NONE
