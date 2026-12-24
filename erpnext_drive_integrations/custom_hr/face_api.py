"""The calls of on-phone (offline) face attendance (P135), for the mobile app. What each takes and answers: API.md.

Kept apart from api.py so the attendance calls there and these can change independently; both are in the version
handshake (contract.py). Writes are POST only; every refusal carries a `code` (face_offline.CODES).
"""
import frappe

from erpnext_drive_integrations.custom_hr import face_settings, request_log


def data(value):
    return frappe.parse_json(value) if isinstance(value, str) else value


@frappe.whitelist(methods=['POST'])
def face_phone_challenge(device_id):
    from erpnext_drive_integrations.custom_hr import face_phone
    return face_phone.challenge(device_id)


@frappe.whitelist(methods=['POST'])
def face_phone_register(device_id, chain, request_id=None):
    # Optional `request_id` (P157): a resend after a lost answer answers the first answer.
    from erpnext_drive_integrations.custom_hr import face_phone
    # A repeat re-reads the phone's state now (revoked since? limits changed?), not the state of the first answer.
    return request_log.once('face_phone_register', request_id, lambda: face_phone.register(device_id, data(chain)),
                            content=dict(device_id=device_id, chain=data(chain)),
                            refresh=lambda: face_phone.fresh_state(device_id))


@frappe.whitelist(methods=['GET'])
def face_phone_status(device_id):
    from erpnext_drive_integrations.custom_hr import face_phone
    return face_phone.status(device_id)


@frappe.whitelist(methods=['POST'])
def face_phone_revoke(name, reason, request_id=None):
    from erpnext_drive_integrations.custom_hr import face_phone
    return request_log.once('face_phone_revoke', request_id, lambda: face_phone.revoke(name, reason),
                            content=dict(name=name, reason=reason))


@frappe.whitelist(methods=['POST'])
def face_phone_lift(name, reason, request_id=None):
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    from erpnext_drive_integrations.custom_hr import face_phone
    return request_log.once('face_phone_lift', request_id, lambda: face_phone.lift(name, reason),
                            content=dict(name=name, reason=reason))


@frappe.whitelist(methods=['POST'])
def face_unblock(name, reason, request_id=None):
    # P172: approve only on the key phone, after the day's check-in; nobody away today.
    from erpnext_drive_integrations.custom_hr import presence
    presence.guard('approve')
    from erpnext_drive_integrations.custom_hr import face_service
    return request_log.once('face_unblock', request_id, lambda: face_service.unblock_face(name, reason),
                            content=dict(name=name, reason=reason))


@frappe.whitelist(methods=['POST'])
def face_download(device_id, since=None, after=None, version=None):
    from erpnext_drive_integrations.custom_hr import face_phone
    return face_phone.download(device_id, since, after, version)


@frappe.whitelist(methods=['POST'])
@face_settings.limited('capture_per_hour', 'face_sync', lambda kwargs: kwargs.get('request_id'))
def face_sync(device_id, captures=None, attempts=None, request_id=None, complete=True):
    from erpnext_drive_integrations.custom_hr import face_sync as sync
    return sync.sync(device_id, data(captures), data(attempts), request_id, complete)


@frappe.whitelist(methods=['POST'])
def face_capture_states(capture_ids):
    """Where the caller's own synced captures stand (P158 6(b)): `Checking` while the server's re-check runs in the
    background, then the decided state. POST only: asking may queue a lost re-check again, and a GET's writes are
    rolled back."""
    from erpnext_drive_integrations.custom_hr import face_sync as sync
    return sync.capture_states(capture_ids)


@frappe.whitelist(methods=['POST'])
def face_reregistration_request(employee, reason, request_id=None):
    from erpnext_drive_integrations.custom_hr import face_sync as sync
    return sync.request_reregistration(employee, reason, request_id)


@frappe.whitelist(methods=['GET'])
def face_standing(employee):
    from erpnext_drive_integrations.custom_hr import face_sync as sync
    return sync.worker_standing(employee)


@frappe.whitelist(methods=['GET'])
def face_addon_manifest():
    from erpnext_drive_integrations.custom_hr import face_phone
    return face_phone.addon_manifest()


@frappe.whitelist(methods=['GET'])
def face_addon_file(name):
    from erpnext_drive_integrations.custom_hr import face_phone
    return face_phone.addon_file(name)


# The limit below is fixed in code, not a setting: a safety limit against abuse of the face service, not an operating
# choice (owner's agent, 22 December 2026).
@frappe.whitelist(methods=['GET'])
@face_settings.limited(30, methods=('GET',))  # a phone asks at app start and after a yes
def own_face(version=None, consent_version=None):
    """P349: the caller's own confirmed face for the phone's "Looks like you" hint; only to the phone app's own sign-in
    (own_face.py). Takes no employee: the person is always the caller."""
    from erpnext_drive_integrations.custom_hr import own_face as own
    return own.own_face(version, consent_version)
