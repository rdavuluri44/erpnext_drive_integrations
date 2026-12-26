"""The calls of the updates that are approved on a phone (P198). `product`: `windows` or `thinclient` (`products`). What they do and refuse: service.py and pcs.py; README.md."""
import frappe

from erpnext_drive_integrations.custom_hr import computer_changes
from erpnext_drive_integrations.custom_hr.access import require_user
from erpnext_drive_integrations.desktop_updates import pcs, service


@frappe.whitelist(methods=['GET'])
def overview(product=None):
    """The administrator's computer, one product: builds, what is out, the phones that count, the PCs."""
    require_user()
    return service.overview(product)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(20, 'POST')
def first_phones(product=None, name=None):
    """The owner's computer: the owner's phone is the first that counts for this product. Answers its `trusted_phones`.
    `name`: `product` in the Windows client's config.json; without it `desktop_updates_product` of the site config, or made of the shown name."""
    require_user()
    return service.first_phones(product, name)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(20, 'POST')
def restart_phones(product=None, reason=None):
    """The owner's computer, when no phone that counts belongs to an administrator any more: ask for a list that begins again.
    Every PC then needs a new setup file."""
    require_user()
    return service.restart_phones(product, reason)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def add_release(product=None, release=None):
    """The administrator's computer: the text of a build's release file. Answers its version and code."""
    require_user()
    return service.add_release(product, release)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def start_release(product=None, version=None, reason=None, paused=0, false_alarm=0, too_old_after=None, paused_below=None):
    """The administrator's computer: ask for the approval of a version, a pause or its end. Answers as
    `custom_hr.api.computer_change_start`, whose status and cancel calls serve here too."""
    require_user()
    return service.start_release(product, version, reason, paused, false_alarm, too_old_after, paused_below)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def start_phones(product=None, reason=None, add=None, remove=None):
    """The administrator's computer: ask for another list of the phones that count."""
    require_user()
    return service.start_phones(product, reason, add, remove)


@frappe.whitelist(methods=['GET'])
def published(product=None):
    """The administrator's computer: one product's update list as its computers read it; 404 while there is none. No guest call:
    it names the approver. The update server gets it from `service.write_published`."""
    require_user()
    data = service.for_administrator(product)
    from werkzeug.wrappers import Response
    response = Response(data or 'Not found\n', status=200 if data else 404,
                        mimetype='application/octet-stream' if data else 'text/plain')
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def pc_told(machine_key=None, version=None, last_good=None, reason=None):
    """The Desk on a Windows PC: how its updater is doing. Always answers {ok: true}."""
    require_user()
    return pcs.told(machine_key, version, last_good, reason)
