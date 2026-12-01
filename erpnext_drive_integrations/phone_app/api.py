"""The phone app's calls of this module (P150 crash reports; Cockpit's card list). Both are for signed-in people only,
and both are refused with `not_available` when the feature switch `phone_app` is off.

- `report_crash(report)`: one crash report, with no personal data (see `crash_rules.py` for the fields).
- `cockpit_cards()`: which of ERPNext's Number Cards this person sees on Cockpit, with what the phone sends to
  ERPNext's own call to read each figure as the person. It computes no figure.
"""
import frappe

from erpnext_drive_integrations.phone_app import cockpit, crash


@frappe.whitelist(methods=['POST'])
def report_crash(report=None):
    """Answers {ok, report_id, repeated, group}. Refusals carry a `code`: crash_invalid, crash_field_not_allowed,
    crash_too_large, crash_rate_limited, request_id_mismatch, not_signed_in, not_allowed (a website or portal
    account, or no employee and none of the app's roles), not_available (the feature is off)."""
    return crash.receive(report)


@frappe.whitelist(methods=['GET', 'POST'])
def cockpit_cards():
    """Answers {cards: [{name, label, type, function, currency, money, color, show_percentage_stats, call, args}],
    skipped: [{name, reason}]}: the phone calls `call` with `args`, signed in as the person, for each figure."""
    crash.require_feature()
    return cockpit.cards(crash.require_user())
