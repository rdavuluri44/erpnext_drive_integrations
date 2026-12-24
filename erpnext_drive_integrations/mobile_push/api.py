"""The app's calls: register this phone for alerts after sign-in, remove it at sign-out. Writes are POST only."""
import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now_datetime

from erpnext_drive_integrations.mobile_push import rules


def _user():
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw(_('Please sign in again.'), frappe.AuthenticationError)
    # The feature switch also closes the calls, not only the hooks (P123 review, 30 November 2026).
    if (frappe.conf.get('cloud_features') or {}).get('mobile_push') is False:
        frappe.throw(_('Phone alerts are switched off on this site.'))
    return user


# A phone registers at sign-in and leaves at sign-out; 30 an hour per person is far more than that, and a looping
# app cannot grow the device list without bound (P123 review).
def _limit(method):
    """30 an hour per person; a resend that only gets its kept first answer is not counted (P157 review)."""
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log.repeats_unlimited(method, lambda kwargs: kwargs.get('request_id'),
                                         rate_limit(limit=30, seconds=60 * 60, methods=['POST'], ip_based=False,
                                                    user_based=True))


@frappe.whitelist(methods=['POST'])
@_limit('register_device')
def register_device(token, platform='android', request_id=None):
    """This phone's push address for the signed-in person. One phone per person: registering a new phone removes
    the older one. An address signed in by someone else moves to the new person. Optional `request_id` (P157): a
    resend answers the first answer; only a fingerprint of the address is kept with it. P353: the person's alerts
    still waiting for a retry are tried at once on this phone; `waiting` says how many (a count only), so the app
    reads its Inbox again."""
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log.once('register_device', request_id, lambda: _register(token, platform),
                            content=dict(token=token, platform=platform))


def _register(token, platform):
    user = _user()
    if platform != 'android' or not rules.valid_token(token):
        frappe.throw(_('This phone could not be registered for alerts.'))
    digest = rules.token_hash(token)
    # P353: the waiting sends first, then the phones. `resend` locks a send and then deletes a phone (DEAD); the same
    # order here means a registration and a retry never wait on each other's locks the other way round.
    waiting = _wake(user, digest)
    old = set(frappe.get_all('Mobile Device', filters={'user': user}, pluck='name'))
    old |= set(frappe.get_all('Mobile Device', filters={'token_hash': digest}, pluck='name'))
    for name in old:
        # delete_permanently: no copy of the phone's address is kept in Deleted Document (P123 review)
        frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
    frappe.get_doc(dict(doctype='Mobile Device', user=user, platform='Android', token=token, token_hash=digest,
                        enabled=1, last_seen=now_datetime())).insert(ignore_permissions=True)
    return {'ok': True, 'waiting': waiting}


def _wake(user, digest):
    """P353: this person's sends waiting for a retry that were last tried on another address (a new phone) are due
    now (the next sweep, queued after this commit, tries them on it); one for this same address (a cold start of
    the same phone) keeps its growing wait and Google's Retry-After. Other people's are left alone. Answers how many
    of the person's sends wait, all of them, so the app reads its Inbox again."""
    from erpnext_drive_integrations.mobile_push import sender
    rows = frappe.get_all(sender.SEND, filters={'user': user, 'state': rules.RETRY}, fields=['name', 'token_hash'])
    woken = [row.name for row in rows if row.token_hash != digest]
    for name in woken:
        frappe.db.set_value(sender.SEND, name, 'next_try', now_datetime(), update_modified=False)
    if woken:
        frappe.enqueue(sender.JOB + 'sweep', queue=sender.queue(), enqueue_after_commit=True)
    return len(rows)


@frappe.whitelist(methods=['POST'])
@_limit('unregister_device')
def unregister_device(token, request_id=None):
    """Sign-out: this phone gets no more alerts for this person. Only the person's own record is removed."""
    from erpnext_drive_integrations.custom_hr import request_log
    return request_log.once('unregister_device', request_id, lambda: _unregister(token), content=dict(token=token))


def _unregister(token):
    user = _user()
    if rules.valid_token(token):
        for name in frappe.get_all('Mobile Device', filters={'user': user, 'token_hash': rules.token_hash(token)},
                                   pluck='name'):
            frappe.delete_doc('Mobile Device', name, ignore_permissions=True, force=True, delete_permanently=True)
    return {'ok': True}
