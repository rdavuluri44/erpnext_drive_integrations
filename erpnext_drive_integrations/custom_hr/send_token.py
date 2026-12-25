"""The send-only token (BG-1b; owner, 6 December 2026, on the developer's BG-1 on #225).

The owner, in their words: "the offline submission is important and we dont need the user to do another signin to
send what he already submitted. its how we want the app need to work. it can't wait for next release".

The phone app opens its stored session only after a fingerprint. Entries finished while offline must still go out
when the network returns, while the phone is locked or the app is closed. For that the key phone, in its normal
signed-in session, asks once for a **send-only token** (`send_token_issue`) and keeps it sealed without a
fingerprint. A request that carries it in the header `X-Unformat-Send-Token` (and no other sign-in) runs as that
person, but only for the calls in `CALLS`:

* `self_check_in` with `offline: true` only (an online check-in needs the normal session; the key's signature on the
  check-in is unchanged: it was signed when it was made);
* `self_check_out` with `offline: true` only (BG-S1, as the check-in);
* `face_sync`; the late saves `self_correct`, `team_tasks.add` (only a task for the person themselves) and
  `team_tasks.act` (only `start`, `wait` and `done` on a task the person is responsible for: BG-S4);
  `phone_heartbeat`; `fence_event` (P288: a site fence entry or exit, not signed: nobody is at the phone);
  `request_status` (only for the person's own request IDs of these calls); `send_token_revoke`;
  a number-check receiver's `number_check_receive` and `number_check_receiver_beat` (RV-S1); the Inbox's
  `waiting`, which under the token answers only the count and each item's mark.

**A signature per late save (BG-S6).** Under the token, `self_correct`, `self_check_out`, `team_tasks.add` and
`team_tasks.act` each carry `late_signed` (base64url of the UTF-8 JSON document the phone signed when the entry was
saved: every field the call sends, the photo as `photo_sha256`, the `user`, the `request_id` and the time it was saved,
`made_at`, or `device_captured_at` for a check-out) and `late_signature` (the phone key's signature over
`unformat-<kind>-v1` and a newline, then those bytes; one kind per call, presence_rules.LATE_KINDS, so neither a
check-in's signature nor another call's can be replayed). The same key (the sign-in service's enrolled phone key) and
the same checks as the offline check-in's (`presence_rules.signed_document`, `verify_signature`). Refusals: `signature_needed`, `signature_invalid`, `signature_mismatch`,
`key_check_unavailable`, and `late_signature_off` for a kind the owner left out of `late_signature_kinds` (P217, S10;
`correction`, `check_out`, `tasks`, all on by default). The signature fields are never part of the request's content, so a request ID is the same
request whichever credential sends it (BG-S5).

Every other call, a REST document route, a page, a request that also carries a cookie session, a bearer token or an
API key, and every verify, approve and pay inside an allowed call, is refused `send_only`, with one exception:
`number_check_receive` marks a number check Matched, which is a verify. It is allowed because every hand-over, under
the token and under the session alike, must carry the receiver phone's own device-key signature over the message (MD,
10 December 2026, option A; `number_check.check_signed_receive`): a copied token alone marks nothing. The token is never a
normal session and never an OAuth token: Frappe does not know it, and only `authenticate` here reads it.

**What it is tied to.** The person, the key phone's sign-in it was issued from (the phone app's sign-in in the
sign-in registry, by a digest of its browser: no session identifier is stored), the phone key enrolled at the time
(a digest of its public key) and a lifetime of `late_save_max_days` (default 7) at most, never past the phone
sign-in's own maximum age. One live token per person and device: issuing again replaces the old one.

**What ends it** (each written on its record, `end_reason`, and in the Activity Log, subject `send-token`):
`replaced` (a new one issued), `revoked` (the app's `send_token_revoke`), `signed_out` (the phone app's sign-in it
came from has ended: sign-out, the sign-in service's logout, the sign-in's maximum age, its tokens revoked),
`user_disabled` (the ERP user disabled, or the Employee no longer Active), `key_suspended`, `sessions_ended` (every
session of the person ended: a suspension, an away-today incident, the admin's `person_block`), `kill_switch`
(`end_other_sessions`), `rekeyed` (a new phone key: a re-key or a replacement enrolled, or the key the token was
issued under is no longer the enrolled one), `expired`.

**Idle (P311; owner and MD, 20 December 2026).** The token is refused `send_token_invalid` (and not ended) while the person
has not opened the app with the fingerprint for the owner's setting `send_key_idle_days` (Phone App Settings, default
3, 1 to 30; owner only): the time of the last request of the key phone's normal app sign-in, which the sign-in
already keeps (`idle`). At the next opening it works again.

**Refusal codes:** `send_only` (a call or use the token does not cover; also the header together with another
sign-in), `send_token_invalid` (unknown, ended or expired: the app asks for a new one at its next unlocked
sign-in), `key_check_unavailable` (the sign-in service could not say which key is enrolled; try again later),
`phone_only` (issue: not the key phone's app sign-in), and the signature's codes above.

**A wake-up to send (BG-S9, 10 December 2026).** Every 15 minutes (`wake_job`), a person with a live token whose key
phone has not been heard for the admin setting `send_wake_after_minutes` (Phone App Settings, default 30, 15 to
240; no request, no heartbeat) gets one data message of kind
`send_wake`, at high priority, with nothing in it but its kind: no name, amount, place or count. On it the app runs its
sending now (what it holds goes out under the token) instead of waiting for Android's next window. One per silence:
the next comes only after the phone was heard again and fell silent again.

Docs: `docs/guides/device-and-presence.md` ("Sending while the phone is locked"), `custom_hr/API.md`.
"""
import datetime
import hashlib
import json
import secrets
import time

import frappe

HEADER = 'X-Unformat-Send-Token'
DOCTYPE = 'Phone Send Token'
RECORD = 'send-token'
LIVE, ENDED = 'Live', 'Ended'
SEND_ONLY = 'send_only'
INVALID = 'send_token_invalid'
LOCAL = 'unformat_send_token'
TOKEN_MAX = 200  # characters: a token longer than any we issue is not looked up
USE_WRITE_EVERY = 60  # seconds: the record's last use is written at most once a minute

# Not an end: the person has not opened the app with the fingerprint for `send_key_idle_days` (P311); refused
# `send_token_invalid` until the next opening, the record stays live.
IDLE = 'idle'
# Why a token ended.
REPLACED, REVOKED, SIGNED_OUT, USER_DISABLED, KEY_SUSPENDED, SESSIONS_ENDED, KILL_SWITCH, REKEYED, EXPIRED = (
    'replaced', 'revoked', 'signed_out', 'user_disabled', 'key_suspended', 'sessions_ended', 'kill_switch',
    'rekeyed', 'expired')

_P = 'erpnext_drive_integrations.'
# The calls a send-only token is accepted by (the full method path), and the name each keeps its request IDs under
# (request_log), for `request_status`.
CALLS = {
    _P + 'custom_hr.api.self_check_in': 'self_check_in',
    _P + 'custom_hr.api.self_check_out': 'self_check_out',
    _P + 'custom_hr.face_api.face_sync': 'face_sync',
    _P + 'custom_hr.api.self_correct': 'self_correct',
    _P + 'team_tasks.api.add': 'team_tasks.add',
    _P + 'team_tasks.api.act': 'team_tasks.act',
    _P + 'custom_hr.api.phone_heartbeat': None,
    # P288 (owner, 17 December 2026): a fence crossing happens with nobody at the phone, so it is sent by the job; not
    # signed by the phone key (a signature needs a fingerprint), like the heartbeat (fence_times.record).
    _P + 'custom_hr.api.fence_event': 'fence_event',
    _P + 'custom_hr.api.request_status': None,
    _P + 'custom_hr.api.send_token_revoke': None,
    # RV-S1 (10 December 2026): a receiver phone hands over the SMS it got and checks in while it is locked. Both
    # still need the admin's designation and the key phone (`number_check._receiver`). `number_check_receive` is a
    # verify (it marks a check Matched); it also needs the receiver phone's device-key signature over the message (MD,
    # 10 December 2026, option A), so a copied token alone marks nothing. The key is registered with the session only.
    _P + 'phone_app.api.number_check_receive': 'number_check_receive',
    _P + 'phone_app.api.number_check_receiver_beat': None,
    # P297 (MD, 18 December 2026): the locked phone's background check reads how many decisions wait and their marks
    # only; `waiting` answers nothing more under this token. The app home (`app_home`) needs the open app.
    _P + 'notifications.api.waiting': None,
}
LOGGED = frozenset(name for name in CALLS.values() if name)
# P241 (3d): the reasons that also remove the person's phone nodes from the private network.
NODES_GO = (USER_DISABLED, KEY_SUSPENDED, SESSIONS_ENDED, REKEYED)  # not KILL_SWITCH: pressed on the key phone, the only phone with a node (review of #360)


def call_names():
    """The calls as the app names them: `self_check_in`, ..., and `team_tasks.add`, `team_tasks.act`."""
    return sorted(('team_tasks.' if '.team_tasks.' in path else '') + path.rsplit('.', 1)[1] for path in CALLS)


# The only task actions a send-only token may send (BG-S4; owner, 6 December 2026): the responsible person's own steps
# on their own task. Every other action (a checker's `confirm` and `reopen`, a manager's `cancel`, `assign` and
# `move_due`, and any action added later) is taken with the app open and unlocked.
TASK_ACTIONS = ('start', 'wait', 'done')


_ = getattr(frappe, '_', None) or (lambda text: text)


def refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.PermissionError)


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def _now():
    return frappe.utils.now_datetime()


def _when(value):
    return value if isinstance(value, datetime.datetime) else frappe.utils.get_datetime(value)


# ---------- this request ----------

def current():
    """The send-only token record this request runs under (a dict with `name` and `user`), or None."""
    return getattr(getattr(frappe, 'local', None), LOCAL, None)


def in_use():
    return current() is not None


def refuse_send_only(what=None):
    refuse(_('This cannot be done while the phone is locked. Open the app and do it there.') + (
        f' ({what})' if what else ''), SEND_ONLY)


def check_offline_check_in(payload):
    """`self_check_in`: with a send-only token only a check-in taken without signal (`offline` true, read as the
    check-in itself reads it, `presence.check_in_proof`)."""
    if in_use() and not (isinstance(payload, dict) and bool(payload.get('offline'))):
        refuse_send_only()


def check_offline_check_out(payload):
    """`self_check_out` (BG-S1): with a send-only token only a check-out taken without signal (`offline` true, read as
    the check-out itself reads it, `service.self_checkout`); an online check-out needs the normal session."""
    if in_use() and not (isinstance(payload, dict) and bool(payload.get('offline'))):
        refuse_send_only()


def task_action_allowed(action):
    """`team_tasks.act`: under a send-only token only `start`, `wait` and `done` (BG-S4); without it every action, as
    the rules decide. That the task is the person's own is checked on the locked task (`team_tasks.service.act`,
    `own_only`)."""
    return not in_use() or action in TASK_ACTIONS


def task_add_allowed(responsible, chat_room=None, chat_event=None):
    """`team_tasks.add` (BG-S4): under a send-only token only a task for the person themselves. Giving a task to
    someone else, leaving it unassigned for a department and making it from a chat message are a manager's or a
    supervisor's acts, taken with the app open and unlocked."""
    if not in_use():
        return True
    return bool(responsible) and responsible == current()['user'] and not (chat_room or chat_event)


# ---------- a signature per late save (BG-S6) ----------

LATE_SIGNED, LATE_SIGNATURE = 'late_signed', 'late_signature'
# Sent beside the content, never part of what is signed: the signature itself, a check-in's own signature (a
# correction carries one, `unformat-check-in-v1`), and the photo, signed as its digest (`photo_sha256`).
NOT_SIGNED = ('signed', 'signature', LATE_SIGNED, LATE_SIGNATURE, 'photo')


def without_signature(payload):
    """The payload without the late save's signature fields: what the call does and what its request ID is kept with
    (request_log) is the same whichever credential sent it (BG-S5)."""
    if isinstance(payload, dict):
        payload.pop(LATE_SIGNED, None)
        payload.pop(LATE_SIGNATURE, None)
    return payload


def _photo_bytes(photo):
    """The photo's bytes as the phone sent them (base64 after the data URL's comma), as at the check-in
    (`service.sent_photo_bytes`): what `photo_sha256` is the digest of."""
    import base64
    import binascii
    if not isinstance(photo, str) or ',' not in photo:
        return None
    try:
        return base64.b64decode(photo.split(',', 1)[1], validate=True)
    except (ValueError, binascii.Error):
        return None


def signed_content(user, content):
    """What the key must have signed for this write: every field sent (but NOT_SIGNED), the photo as `photo_sha256`
    (or nothing without one), and the person."""
    from erpnext_drive_integrations.custom_hr import presence_rules as rules
    sent = {key: value for key, value in (content or {}).items() if key not in NOT_SIGNED}
    photo = _photo_bytes((content or {}).get('photo'))
    sent['photo_sha256'] = rules.photo_digest(photo) if photo else None
    sent['user'] = user
    return sent


def late_kind(call):
    """The owner's switch a late save's call falls under (`late_signature_kinds`; P217, S10)."""
    return {'self_correct': 'correction', 'self_check_out': 'check_out'}.get(call, 'tasks')


def _late_check(user, call, content, late_signed, late_signature):
    """(problem, document): why this write's late signature is refused, as (code, sentence), or None with the document
    the phone signed. The write must carry `late_signed` (base64url of the UTF-8 JSON document the phone signed when
    the entry was saved) and `late_signature` (the phone key's ECDSA P-256 SHA-256 signature, base64url, over
    `unformat-<kind>-v1\n` and those exact bytes; the kind is the call's own, presence_rules.LATE_KINDS). The document
    must name the request ID and the time the entry was saved, and say exactly what was sent (signed_content)."""
    from erpnext_drive_integrations.custom_hr import app_settings
    from erpnext_drive_integrations.custom_hr import presence_rules as rules
    from erpnext_drive_integrations.custom_hr import signin_service
    if late_kind(call) not in app_settings.value('late_signature_kinds'):
        return ('late_signature_off', _('This is not sent on its signature from when it was saved here. Open the app '
                                        'and send it there.')), None
    if not late_signed or not late_signature:
        return ('signature_needed', _('Sent while the phone is locked, this needs the phone key\'s signature from when '
                                      'it was saved. Open the app and send it there.')), None
    try:
        raw, document = rules.signed_document(late_signed)
        try:
            key = signin_service.phone_public_key(user)
        except signin_service.Unavailable:
            return ('key_check_unavailable', _('The phone\'s key cannot be checked right now. Try again in a '
                                               'moment.')), None
        ok = rules.verify_signature(key, rules.LATE_KINDS[call], raw, late_signature)
    except rules.RuleError as error:
        return (error.code, str(error)), None
    if not ok:
        return ('signature_invalid', _('The phone\'s key did not sign this. Open the app and send it there.')), None
    sent = signed_content(user, content)
    for needed in ('request_id', rules.late_time_field(call)):
        if document.get(needed) in (None, '') or sent.get(needed) in (None, ''):
            return ('signature_mismatch', _('What was sent differs from what the phone signed ({0}).').format(
                needed)), None
    wrong = rules.late_save_mismatch(document, sent)
    if wrong:
        return ('signature_mismatch', _('What was sent differs from what the phone signed ({0}).').format(wrong)), None
    return None, document


def late_signature_problem(call, content, late_signed, late_signature):
    """Under a send-only token, why this write's signature is refused, as (code, sentence), or None; without the token
    always None (BG-S12: a write from the open app's session is proven by its own signature, and its late fields are
    dropped unchecked). See _late_check."""
    if not in_use():
        return None
    return _late_check(current()['user'], call, content, late_signed, late_signature)[0]


def late_document(call, content, late_signed, late_signature):
    """P217 (S10), part 2 (BG-S11, O4): the late signature as the write's proof, with or without the send-only token:
    the document the phone signed when the entry was saved, checked as `_late_check` checks it, or refused with its
    code. One fingerprint for a correction kept to send later, instead of two."""
    user = current()['user'] if in_use() else frappe.session.user
    problem, document = _late_check(user, call, content, late_signed, late_signature)
    if problem:
        refuse(problem[1], problem[0], frappe.ValidationError)
    return document


def check_late_signature(call, content, late_signed, late_signature):
    """late_signature_problem, refused with its code (attendance's calls; the team tasks answer it instead)."""
    problem = late_signature_problem(call, content, late_signed, late_signature)
    if problem:
        refuse(problem[1], problem[0], frappe.ValidationError)


def check_logged_call(method):
    """`request_status`: under a send-only token only the request IDs of the calls it may send."""
    if in_use() and str(method or '').split(':', 1)[0] not in LOGGED:
        refuse_send_only()


# ---------- the key and the sign-in it is tied to ----------

def key_mark(user):
    """A digest of the person's enrolled phone key (its public key, as the sign-in service gives it). The sign-in
    service not answering is a refusal (`key_check_unavailable`), never a pass."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        key = signin_service.phone_public_key(user)
    except signin_service.Unavailable:
        refuse(_('The phone\'s key cannot be checked right now. Try again in a moment.'), 'key_check_unavailable',
               frappe.ValidationError)
    return digest(json.dumps(key, sort_keys=True))


def sign_in_live(user, mark):
    """The binding of the phone app's sign-in the token was issued from, while it is still live (else None): an Active
    app token of the person whose binding (portal.mobile) comes from the same browser sign-in and is itself active (not
    signed out, not revoked at the sign-in service, not older than the native sign-in's maximum age, the user enabled).
    Frappe revokes a token when it is refreshed and when the app signs out, so a live sign-in has a live token. When
    more than one Active token shares that sign-in, the one opened last (P311: a stale one never makes the person
    look idle)."""
    from erpnext_drive_integrations.portal import mobile, sso
    clients = mobile.clients()
    if not clients:
        return None
    mobile.init_state()
    names = frappe.get_all('OAuth Bearer Token', filters={'client': ['in', sorted(clients)], 'status': 'Active',
                                                         'user': user}, pluck='name')
    live = []
    for name in names:
        with sso.registry() as db:
            binding = db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',
                                 (mobile.digest(name), frappe.local.site)).fetchone()
        if binding is not None and binding['user'] == user and digest(binding['browser']) == mark and \
                mobile.binding_device(binding) == 'phone' and mobile.active(binding):
            live.append(binding)
    return max(live, key=_opened_at, default=None)


def _opened_at(binding):
    """When the app was last opened on this sign-in (`last_seen`), else when it signed in."""
    from erpnext_drive_integrations.portal import mobile
    return int(binding['last_seen'] if 'last_seen' in binding.keys() and binding['last_seen'] else
               mobile.signed_in_at(binding))


def idle(binding, now=None):
    """P311 (owner and MD, 20 December 2026): whether the person has not opened the app with the fingerprint for
    `send_key_idle_days`. An opening is a request of the key phone's normal app sign-in (`presence.check_request`
    writes the binding's `last_seen`, at most once a minute; a background renewal of the sign-in keeps it, and a
    request under this token never touches it). No new personal data: the time the sign-in already keeps."""
    from erpnext_drive_integrations.custom_hr import app_settings
    from erpnext_drive_integrations.portal import mobile
    days = int(app_settings.value('send_key_idle_days'))
    return (now or time.time()) - _opened_at(binding) > days * mobile.DAY


def _sign_in_ends_at(binding):
    """When the phone app's sign-in reaches its maximum age (portal.mobile), on the server's clock."""
    from erpnext_drive_integrations.portal import mobile
    left = mobile.signed_in_at(binding) + mobile.max_sign_in_days() * mobile.DAY - time.time()
    return _now() + datetime.timedelta(seconds=max(0, int(left)))


# ---------- records ----------

FIELDS = ['name', 'user', 'device', 'status', 'expires_at', 'session_mark', 'key_mark', 'last_used_at']


def _live(user):
    return frappe.get_all(DOCTYPE, filters={'user': user, 'status': LIVE}, pluck='name')


def note(user, text):
    """The Activity Log, as the kill switch writes it (`send-token: ...`). Never stops what it records; never holds
    the token or a digest of it."""
    try:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{RECORD}: {text}'[:140], 'content': text,
                        'operation': '', 'status': 'Success', 'user': user}).insert(ignore_permissions=True)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD} not recorded')


def _end_one(name, why):
    frappe.db.set_value(DOCTYPE, name, {'status': ENDED, 'ended_at': _now(), 'end_reason': why},
                        update_modified=False)


def end(user, why):
    """End every live send-only token of the person, with the reason. Answers how many. Never fails the caller's
    own work (a sign-out, a suspension, the kill switch): an error is logged."""
    if not user:
        return 0
    if why in NODES_GO:
        # P241 (3d): the person's phone nodes on the private network go too (a job; nothing where phones do not join).
        from erpnext_drive_integrations.private_network import phone
        phone.remove_nodes_later(user, why)
    try:
        names = _live(user)
        for name in names:
            _end_one(name, why)
    except Exception:  # noqa: BLE001
        frappe.log_error(title=f'{RECORD}: not ended ({why})')
        return 0
    if names:
        note(user, f'ended ({why})')
    return len(names)


# ---------- issue and revoke (the app's calls) ----------

def issue():
    """From the key phone's own app sign-in (the native token whose sign-in is the phone): a new send-only token,
    which replaces the person's live one. Answers the token once; the server keeps only its digest."""
    from erpnext_drive_integrations.custom_hr import late_save, presence
    from erpnext_drive_integrations.custom_hr import presence_rules as rules
    from erpnext_drive_integrations.portal import mobile
    if in_use():
        refuse_send_only()
    user = frappe.session.user
    binding = mobile.token_binding_now()
    if binding is None or presence.request_device() != rules.PHONE or mobile.binding_device(binding) != rules.PHONE:
        refuse(_('Only the app on the phone that holds your key can ask for this.'), rules.PHONE_ONLY)
    if presence.suspended(user):
        refuse(_('Your sign-in key is suspended. HR or the admin will contact you.'), 'key_suspended',
               frappe.AuthenticationError)
    key = key_mark(user)
    days = late_save.max_days()
    now = _now()
    expires = min(now + datetime.timedelta(days=days), _sign_in_ends_at(binding))
    replaced = 0
    for name in _live(user):
        _end_one(name, REPLACED)
        replaced += 1
    raw = secrets.token_urlsafe(32)
    doc = frappe.get_doc(dict(doctype=DOCTYPE, user=user, device=rules.PHONE, status=LIVE, issued_at=now,
                              expires_at=expires, session_mark=digest(binding['browser']), key_mark=key,
                              token_hash=digest(raw)))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    note(user, f'issued until {expires:%Y-%m-%d %H:%M}' + (f' (replaced {replaced})' if replaced else ''))
    return {'token': raw, 'header': HEADER, 'expires_at': str(expires), 'max_days': days,
            'calls': call_names()}


def revoke():
    """The app ends its send-only token (at sign-out, or when it no longer needs one). Under the token itself only
    that token ends; from a normal session every live one of the person. Answers `ended`."""
    record = current()
    if record is not None:
        _end_one(record['name'], REVOKED)
        note(record['user'], f'ended ({REVOKED})')
        return {'ended': 1}
    user = frappe.session.user
    names = _live(user)
    for name in names:
        _end_one(name, REVOKED)
    if names:
        note(user, f'ended ({REVOKED})')
    return {'ended': len(names)}


# ---------- every request (auth hook) ----------

def _method():
    from erpnext_drive_integrations.portal import mobile
    request = getattr(frappe.local, 'request', None)
    return mobile.method_path(getattr(request, 'path', None)) if request is not None else None


def _overridden(method):
    try:
        return method in (frappe.get_hooks('override_whitelisted_methods') or {})
    except Exception:  # noqa: BLE001 - no hooks to read: nothing is overridden
        return False


def why_not(record):
    """Why a live record can no longer be used (one of the end reasons, or IDLE: not now, but not ended), or None. A
    sign-in service that cannot say
    which key is enrolled refuses this request (`key_check_unavailable`) without ending the token."""
    from erpnext_drive_integrations.custom_hr import presence
    user = record['user']
    if _when(record['expires_at']) <= _now():
        return EXPIRED
    if not frappe.db.get_value('User', user, 'enabled'):
        return USER_DISABLED
    if presence.suspended(user):
        return KEY_SUSPENDED
    binding = sign_in_live(user, record['session_mark'])
    if binding is None:
        return SIGNED_OUT
    if key_mark(user) != record['key_mark']:
        return REKEYED
    if idle(binding):
        return IDLE
    return None


def authenticate():
    """`auth_hooks`, before the device and presence check: a request carrying `X-Unformat-Send-Token` runs as the
    token's person for the calls in CALLS, and is refused for anything else. A request without the header is not
    touched."""
    raw = str(frappe.get_request_header(HEADER) or '').strip()
    if not raw:
        return
    method = _method()
    if (frappe.get_request_header('Authorization') or frappe.session.user not in (None, '', 'Guest')
            or method not in CALLS or _overridden(method)):
        refuse_send_only()
    record = frappe.db.get_value(DOCTYPE, {'token_hash': digest(raw)}, FIELDS, as_dict=True) \
        if len(raw) <= TOKEN_MAX else None
    if not record or record['status'] != LIVE:
        refuse(_('This phone must be opened and unlocked once before it can send.'), INVALID,
               frappe.AuthenticationError)
    why = why_not(record)
    if why == IDLE:
        # Not ended: it works again once the person opens the app with the fingerprint.
        refuse(_('This phone must be opened and unlocked once before it can send.'), INVALID,
               frappe.AuthenticationError)
    if why:
        # Ended by a job queued now, whatever this request does: the refusal rolls the request back, and nothing in
        # a request commits (as presence._enqueue).
        frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, name=record['name'], user=record['user'],
                       why=why)
        refuse(_('This phone must be opened and unlocked once before it can send.'), INVALID,
               frappe.AuthenticationError)
    form = frappe.local.form_dict
    frappe.set_user(record['user'])
    frappe.local.form_dict = form  # set_user clears it (as Frappe's own token sign-ins restore it)
    setattr(frappe.local, LOCAL, {'name': record['name'], 'user': record['user']})
    for cached in ('p172_device', 'p172_passed'):
        if hasattr(frappe.local, cached):
            delattr(frappe.local, cached)
    now = _now()
    last = record.get('last_used_at')
    if not last or (now - _when(last)).total_seconds() >= USE_WRITE_EVERY:
        frappe.db.set_value(DOCTYPE, record['name'], 'last_used_at', now, update_modified=False)


JOB = 'erpnext_drive_integrations.custom_hr.send_token.end_job'


def end_job(name, user, why):
    """Background job: one record found unusable at its use is ended, once (the worker commits)."""
    if frappe.db.get_value(DOCTYPE, name, 'status') != LIVE:
        return 0
    _end_one(name, why)
    note(user, f'ended ({why})')
    return 1


# ---------- document events and the scheduler ----------

def user_changed(doc, method=None):
    """User, on_update: a disabled user's send-only tokens end. An enabled one who no longer has the HR or admin role that
    let them on the private network without an Employee record leaves it (P241)."""
    if not doc.get('enabled'):
        end(doc.name, USER_DISABLED)
        return
    from erpnext_drive_integrations.private_network import phone
    phone.record_changed(doc.name)


def employee_changed(doc, method=None):
    """Employee, on_update: an Employee no longer Active ends their user's send-only tokens, also when the same save takes
    the user off the Employee. Not for a user who has another, Active Employee (as `private_network.phone._on_record`): an
    old Left record that is tidied up ends nobody's work. A user taken off an Active Employee keeps their token, but
    leaves the private network when they may not be on it without a record (P241)."""
    before = doc.get_doc_before_save()
    was = before.get('user_id') if before else None
    if doc.get('status') and doc.get('status') != 'Active':
        for user in dict.fromkeys((doc.get('user_id'), was)):
            if user and 'Active' not in frappe.get_all('Employee', filters={'user_id': user}, pluck='status'):
                end(user, USER_DISABLED)
    elif was and was != doc.get('user_id'):
        from erpnext_drive_integrations.private_network import phone
        phone.record_changed(was)


def employee_deleted(doc, method=None):
    """Employee, after_delete: the user it named may have no record left (P241)."""
    from erpnext_drive_integrations.private_network import phone
    phone.record_changed(doc.get('user_id'))


WAKE_MARK = 'unformat:send_wake:'


def wake_job():
    """Every 15 minutes (BG-S9): one content-free `send_wake` to each person whose key phone holds a live send-only
    token and has not been heard for `send_wake_after_minutes`, once per silence (tried again while Google takes it for none
    of their phones). Answers how many people were woken."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence
    from erpnext_drive_integrations.mobile_push import rules as push_rules
    from erpnext_drive_integrations.notifications import service
    sender = service._sender()
    if not sender:
        return 0
    now = int(time.time())
    silent = int(app_settings.value('send_wake_after_minutes')) * 60  # range-checked when read (15 to 240)
    woken = 0
    for user in sorted(set(frappe.get_all(DOCTYPE, filters={'status': LIVE}, pluck='user'))):
        beat = presence.phone_beat(user)
        heard = int(beat['at']) if beat else 0
        if now - heard < silent or frappe.cache.get_value(WAKE_MARK + user) == heard:
            continue
        # One person at a time, so the mark is written only when Google took the message for a phone of theirs: a
        # wake-up that did not go is tried again at the next run of the same silence.
        if sender.deliver([user], push_rules.SEND_WAKE):
            frappe.cache.set_value(WAKE_MARK + user, heard, expires_in_sec=2 * 86400)
            woken += 1
    return woken


def expire_job():
    """Hourly: live records past their time are marked ended (`expired`); a use is refused at its expiry anyway."""
    names = frappe.get_all(DOCTYPE, filters={'status': LIVE, 'expires_at': ['<=', _now()]}, pluck='name')
    for name in names:
        _end_one(name, EXPIRED)
    return len(names)
