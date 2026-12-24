"""The person's own registered face for the phone's "Looks like you" hint at their own check-in (P349; the owner and
the MD, 19 and 21 December 2026).

The phone keeps it sealed with its data key in its no-backup folder and only shows a hint; the server's own match
(`face_service.check_own_face`) stays the only decision. Answered only:

* to the caller about the caller: `own_face` takes no employee or user, so another person's face can never be asked
  for (the Employee is the one whose `user_id` is the session's user, and only when that link counts: #391's stamp);
* to the phone app's own sign-in (`from_phone_app`): the request carries our native app's checked token
  (portal/mobile.validate) whose sign-in device is `phone`, and no send-only token. A Desk or browser session, a
  tablet, a QR sign-in, an API key or another OAuth client is refused (`phone_app_only`), so face templates never
  reach a computer;
* for a confirmed registration: one still waiting for the project manager, a blocked face or none answers
  `registered: false`;
* while the owner's switch `own_face_hint` is yes, and for the consent sentence the phone asked (`consent_version`).

One log line per answer that carries a face (who, when, version; never the numbers).
"""
import hashlib

import frappe

# The consent card's sentence and its version (the owner has the texts; a new sentence: raise the version, and every
# phone asks again before it fetches). The app keeps the same sentence as its fallback (core OwnFace.CONSENT).
CONSENT_TEXT = ('Keep a protected copy of your own registered face on this phone? It only shows "Looks like you" when '
                'you check in. The office\'s check stays final, and nothing else changes. The copy is deleted when you '
                'sign out, when your face is registered again, or when the phone has been offline too long. You can '
                'say no: check-in works the same.')
CONSENT_VERSION = '1'
MOST_TEMPLATES = 20
PHONE = 'phone'


def refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import face_service
    face_service.refuse(message, code, exc or frappe.PermissionError)


def switched_on():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value('own_face_hint') == 'yes'


def from_phone_app():
    """True only for a request signed in by our phone app on a phone: its checked native token's device is `phone`
    (the same device kind the request trace records, portal/trace.who), and no send-only token. The device of a cookie
    session is not taken: a browser could carry a phone's session cookie, never the app's bound token."""
    from erpnext_drive_integrations.custom_hr import send_token
    from erpnext_drive_integrations.portal import mobile
    binding = mobile.token_binding_now()
    return binding is not None and mobile.binding_device(binding) == PHONE and not send_token.in_use()


def employee_of(user):
    """The caller's active Employee record, only when its link to the user counts (#391's stamp,
    `hr_writes.link_counts`): an HR user who sets another person's record to their own account gets nothing."""
    from erpnext_drive_integrations.custom_hr import hr_writes
    employee = frappe.db.get_value('Employee', {'user_id': user, 'status': 'Active'}, 'name')
    return employee if employee and hr_writes.link_counts(employee, user) else None


def offer(user):
    """bootstrap's `own_face`: the consent sentence and its version, or None (the switch off, or no Employee whose
    link counts)."""
    if not switched_on() or not employee_of(user):
        return None
    return {'consent_text': CONSENT_TEXT, 'consent_version': CONSENT_VERSION}


def wants_files(user):
    """The face model files for a person the hint is offered to (the owner, 21 December 2026: every phone that shows
    the hint downloads the model once). Only the public model files; no other person's face."""
    return switched_on() and bool(employee_of(user))  # the link must count (employee_of)


def _templates(employee):
    """(model_id, packed templates) of the confirmed registration, registration first, then the self-update ones, at
    most MOST_TEMPLATES; None when there is none for the current model or the face is blocked."""
    from erpnext_drive_integrations.custom_hr import face_crypto, face_service
    if not face_service.registered(employee):
        return None
    if frappe.db.exists(face_service.BLOCKED, {'employee': employee, 'templates': ['is', 'set']}):
        return None
    model_id = str(face_service.engine().model_id)
    theirs = face_service.active_templates(model_id, [employee]).get(employee)
    if not theirs:
        return None
    found = (list(theirs['registration']) + list(theirs['adaptive']))[:MOST_TEMPLATES]
    return (model_id, [face_crypto.pack_template(t) for t in found]) if found else None


def version_of(model_id, packed, match_line):
    """Changes with the model, the templates and the match line, so a raised line reaches the phone too."""
    return hashlib.sha256('|'.join([model_id, repr(float(match_line)), *packed]).encode()).hexdigest()[:16]


def no_store():
    headers = getattr(frappe.local, 'response_headers', None)
    if headers is not None:
        headers['Cache-Control'] = 'no-store, private'
        headers['X-Content-Type-Options'] = 'nosniff'


def own_face(version=None, consent_version=None):
    from erpnext_drive_integrations.custom_hr import face_settings, handshake
    from erpnext_drive_integrations.custom_hr.access import require_user
    user = require_user()
    no_store()
    if not from_phone_app():
        refuse('Your own face is sent only to the app on your phone.', 'phone_app_only')
    if not switched_on():
        refuse('The face hint is not offered on this server.', 'own_face_off')
    if str(consent_version or '') != CONSENT_VERSION:
        refuse('The question about the face hint has changed. Answer it again in the app.', 'consent_changed',
               frappe.ValidationError)
    settings = face_settings.values()
    days = int(settings['days_without_contact_wipe'])
    now = {'user': user, 'wipe_after_days': days, 'server_now_utc': handshake.clock()['server_now_utc']}
    employee = employee_of(user)
    found = _templates(employee) if employee else None
    if not found:
        return {**now, 'registered': False}
    model_id, packed = found
    current = version_of(model_id, packed, settings['match_line'])
    if version and str(version) == current:
        return {**now, 'registered': True, 'unchanged': True, 'version': current}
    frappe.logger('own_face').info({'user': user, 'version': current})
    return {**now, 'registered': True, 'employee': employee, 'version': current, 'model_id': model_id,
            'templates': packed, 'match_line': settings['match_line']}
