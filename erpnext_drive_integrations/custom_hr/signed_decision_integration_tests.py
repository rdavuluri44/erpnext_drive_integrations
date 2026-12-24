"""Live checks of what the signed decisions' one-use mark relies on (P217, S10), against the installed Frappe.

Run on a test site only: `bench --site <site> execute
erpnext_drive_integrations.custom_hr.signed_decision_integration_tests.run`. Writes nothing to the database (the
transactions it ends are empty) and only its own marks to the cache, which it deletes.

* Frappe runs `frappe.db.after_rollback` callbacks at a rollback, and its `commit` empties them: a decision that was
  carried out keeps its mark; one refused (rolled back) releases it (S10). If Frappe ever stopped emptying them at a
  commit, a carried-out decision's mark would be released by any later rollback, and this check fails.
* A savepoint rollback does not run them (a refused step inside a call is not a refused request).
* `presence.once_only` on the real cache: the mark is set once, refused again, released by a rollback, kept after a
  commit, and kept in a request that made and paid a Payment Entry online (`keep_mark_for`; the MD's decision of
  11 December 2026 releases every other decision, a pay included).
"""
import secrets

import frappe

from erpnext_drive_integrations.custom_hr import app_settings, presence


def run():
    app_settings.require_test_tier()
    checks = []

    def check(label, condition):
        assert condition, label
        checks.append(label)

    frappe.db.commit()  # start from an empty transaction
    ran = []
    frappe.db.after_rollback.add(lambda: ran.append('rolled back'))
    frappe.db.commit()
    frappe.db.rollback()
    check('a commit empties the rollback callbacks', ran == [])
    frappe.db.after_rollback.add(lambda: ran.append('rolled back'))
    frappe.db.savepoint('p217_check')
    frappe.db.rollback(save_point='p217_check')
    check('a savepoint rollback does not run them', ran == [])
    frappe.db.rollback()
    check('a rollback runs them', ran == ['rolled back'])

    # PAYMENT-3 (docs/upstream-customizations.md), enforced: the installed RazorpayX keys each payout by the Payment
    # Entry's name. If this fails, `pay_resend_after_rollback` has no effect (every pay keeps its mark) until reviewed.
    if 'razorpayx_integration' in frappe.get_installed_apps():
        check('RazorpayX keys a payout by the Payment Entry name', presence.payout_key_is_entry_name())
    # Third review, 5, with Frappe's own document flags: a Payment Entry inserted in this request and submitted later
    # in it keeps its mark; one from before does not.
    entry = frappe.new_doc('Payment Entry')
    entry.name, entry.make_bank_online_payment = 'P217-CHECK-' + secrets.token_hex(4), 1
    check('a Payment Entry from before is not new', not entry.flags.get('in_insert') and not presence.keep_mark_for(entry))
    presence.note_new_entry(entry)
    check('inserted, then submitted in the same request: new', presence.keep_mark_for(entry))
    frappe.local.p217_new_entries = set()

    user = frappe.session.user
    keys = []

    def mark(signature):
        import hashlib
        key = 'p217:decision:' + hashlib.sha256(signature.encode()).hexdigest()
        keys.append(key)
        return frappe.cache.get(frappe.cache.make_key(key))

    def used(signature, request_id):
        try:
            presence.once_only(signature, user, request_id, 120)
            return False
        except frappe.ValidationError:
            frappe.clear_messages()
            return True

    try:
        for label, pays in (('a verify, approve or pay', False), ('a new Payment Entry paid online', True)):
            frappe.local.p217_no_release = pays
            signature, request_id = secrets.token_hex(16), 'p217-check-' + secrets.token_hex(8)
            check(f'{label}: the first use passes', not used(signature, request_id))
            check(f'{label}: the mark is on the real cache', mark(signature) is not None)
            check(f'{label}: a second use is refused', used(signature, request_id))
            frappe.db.rollback()
            check(f'{label}: a rollback ' + ('keeps' if pays else 'releases') + ' the mark',
                  (mark(signature) is not None) == pays)
            if not pays:
                check(f'{label}: the resend passes', not used(signature, request_id))
                frappe.db.commit()
                frappe.db.rollback()
                check(f'{label}: after a commit a later rollback keeps the mark', mark(signature) is not None)
        print('SIGNED_DECISION_INTEGRATION_PASS', len(checks), checks)
    finally:
        frappe.local.p217_no_release = False
        frappe.db.rollback()
        for key in keys:
            frappe.cache.delete_value(key)
