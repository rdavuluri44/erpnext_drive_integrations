"""A verified mobile number reaches a vendor's onboarding record (P184). The number was checked by `phone_app.vendor_check`
(the vendor's own phone sent an SMS from it); here the vendor's onboarding link and the check's token meet.

`attach_number(key, check)`: POST, the onboarding link's key (as the form's own calls) and the check's token. It
attaches once per check, once per record, within `vendor_check_token_minutes` of the match, and for an invited vendor
only the number the invitation was made for. The record keeps the number, when it was verified and how.

NOT yet reachable from the internet: it is not in `respond.GUEST_METHODS`, so the respond host refuses it, and the
form has no step for it. Both come with the vendor request page (see the decision log, P184, vendors).
"""
import frappe

from erpnext_drive_integrations.onboarding import vendor
from erpnext_drive_integrations.onboarding.respond import log, system_save
from erpnext_drive_integrations.phone_app import vendor_check


@frappe.whitelist(allow_guest=True, methods=["POST"])
def attach_number(key, check=None):
    req, channel, doc = vendor._open_form(key)
    done = vendor_check.attach(check, doc.name, invited=doc.invite_mobile, already=doc.mobile_verified_number)
    doc.mobile_verified_number, doc.mobile_verified_on = done["number"], done["verified_at"]
    doc.mobile_verified_how = "SMS sent from this number to the company's receiving number"
    system_save(doc)
    log(req, "Mobile number verified", channel, "by SMS")
    return {"ok": True, "number": done["number"]}
