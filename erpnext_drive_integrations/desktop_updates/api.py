"""The calls of the Windows client's updates (P198). What they do and refuse: service.py and pcs.py; README.md."""
import frappe

from erpnext_drive_integrations.custom_hr import computer_changes
from erpnext_drive_integrations.custom_hr.access import require_user
from erpnext_drive_integrations.desktop_updates import pcs, service


@frappe.whitelist(methods=['GET'])
def overview():
    """The administrator's computer: builds, what is out, the phones that count, the PCs."""
    require_user()
    return service.overview()


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(20, 'POST')
def first_phones(product):
    """The owner's computer: the owner's phone is the first that counts. Answers `trusted_phones` for config.json."""
    require_user()
    return service.first_phones(product)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def add_release(release):
    """The administrator's computer: the text of a build's release file. Answers its version and code."""
    require_user()
    return service.add_release(release)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def start_release(version, reason=None, paused=0, false_alarm=0, too_old_after=None, paused_below=None):
    """The administrator's computer: ask for the approval of a version, a pause or its end. Answers as
    `custom_hr.api.computer_change_start`, whose status and cancel calls serve here too."""
    require_user()
    return service.start_release(version, reason, paused, false_alarm, too_old_after, paused_below)


@frappe.whitelist(methods=['POST'])
@computer_changes.limited(60, 'POST')
def start_phones(reason=None, add=None, remove=None):
    """The administrator's computer: ask for another list of the phones that count."""
    require_user()
    return service.start_phones(reason, add, remove)


@frappe.whitelist(allow_guest=True, methods=['GET'])
def published():
    """The update list as the PCs read it, for the server that offers the updates; 404 while there is none. Public, as the
    updates are: a paused PC is not on the private network. It holds the approver's sign-in name and reason."""
    from werkzeug.wrappers import Response
    data = service.published()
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
