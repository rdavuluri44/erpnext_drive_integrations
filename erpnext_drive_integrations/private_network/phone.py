"""Phones join the private network (P241, built ahead and merged off; the owner decides the switch-on date): the key
phone's one-time join key, `custom_hr.api.pn_join`.

The phone app carries its own node (a userspace node inside the app, no VPN). After the person signed in and unlocked
the app, it asks once for a join key and joins the control server with it; later starts reuse the kept node and need
no key. Built ahead (#225, 3a to 3h and B71; the owner's answers of 14 December 2026 on #360: keys only from a narrow
key service on the Headscale host, phones reach the ERP only), so it is **off** until the owner switches it on:
the Phone App Settings switch `private_network` (B71, default no), the phones' values in the site config
(`cloud_private_network.phones`, absent by default) and the narrow key service next to the control server (P234's
approval service, `cloud_thinclient_approval`) must all be set. The join key is made only by that service
(`thinclient_approval.Service.phone_key`): the control server's admin key, where the ERP holds one for the Devices
page, never makes a phone's key, so the owner's switch plus a site config can never start minting with it.

Who gets a key: only the app on the key phone (its own app sign-in, as `send_token.issue`), with the phone key's
signature over this very request (`X-Signed-Decision`, as every verify, approve and pay: a stolen sign-in token alone
gets no key), the enrolled phone key readable, a key not suspended, an Active Employee record (without any record only
HR or the admin; owner, 23 December 2026) and, when `private_network_roles` names roles, one of them. At most
`private_network_joins_per_day` keys per person a day, counted for each person in an atomic cache counter (every ask
counts), and recorded **before** the key is made (a record that cannot be written makes no
key; a key the service returns without its id and `createdAt` is refused; the ERP commits the key's record, then
acknowledges the key to the service, which expires a key not acknowledged in about 2 minutes; any error between making
the key and returning it expires it by its id). The key is
single-use, tagged `tag:phone`, valid for `private_network_key_minutes` but never past the phone sign-in's own end; the
server returns it once and keeps only its id and `createdAt`, in the record **Phone Network Key** (B3; owner, 21
December 2026), written only here, as the system (staff have no create or write rights on it), so the Devices list
can name the person a phone node belongs to and the removal finds the person's keys. A node is matched on id and
`createdAt`, so a rebuilt control server, whose key ids restart, never names the wrong person (review 7912164769,
blocker 3). The Activity Log row stays as a plain record of the event; nothing trusts it. The control server's API key never leaves the server; a log line names only the service's status code,
never the key.

**Removal (3d):** when the person's sessions are all ended (a key suspension, an away-today incident, the admin's
`person_block`), the user disabled or the Employee no longer Active, no Employee record left and neither HR nor the admin
(`record_changed`, and a look at everyone once a day), or a new phone key, a job on the `short` queue
asks the key service to expire the person's join keys that may still be used and then to delete every `tag:phone` node
whose join key (id and `createdAt`) was made for that person (`remove_nodes_later`, from `send_token.end`). It runs at
once and again after the commit. A `pn_join` at the same moment: it records its key, commits, and only then checks once
more that the person is still signed in; so either the job finds the key's record, or `pn_join` sees the end and
expires the key itself. The Devices page's admin key is not used for it. The keys' records are marked before the service
is asked; what is not finished is tried again every 5 minutes until it is (`retry_removals`), with an entry in the admin
alert inbox after an hour; the key service goes on by itself as well.

Refusal codes (beside the sentence, `request_log.refuse`): `private_network_off`, `phone_only`, the signature's
(`signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`,
`decision_too_old`), `key_check_unavailable`, `key_suspended`, `private_network_not_allowed`, `too_many_joins`,
`sign_in_ending`, `control_unavailable`; `send_only` under a send-only token.
"""
import datetime

import frappe

from erpnext_drive_integrations.private_network import rules, thinclient_approval

RECORD = 'private-network: phone key '
KEYS = 'Phone Network Key'  # the trusted record: named '<key id> <createdAt>'
CAN_JOIN_HEADER = 'X-App-Private-Network'  # `1`: the app says it carries the node library and this phone can load it
NEW = 'new'  # the record's id until the control server has made the key
REMOVED = 'private-network: phone nodes removed'
JOB = 'erpnext_drive_integrations.private_network.phone.remove_nodes_job'
MIN_SECONDS = 60  # a key shorter than this is useless: the sign-in ends first (`sign_in_ending`)
REMOVAL_ALERT = 'phone-nodes-not-removed'  # the alert's key
REMOVAL_TITLE = 'Phones that should be off the private network may still be on it'  # the marks are on keys, not phones
REMOVAL_ALERT_HOURS = 1  # a removal not finished for this long is told in the admin alert inbox
RECORD_CHECK = 'employee_record_check'  # why nodes go: `_on_record` says no; the job asks it, not the save
LOOKED = 'p241:record_check'  # set for a day once everyone with a join key was looked at (`_look_at_everyone`)
REMOVE_MAX = 200  # key ids sent to the key service in one call (its limit)
# 3c (#225), decided by the owner on 14 December 2026: only a narrow key service on the Headscale host mints the key,
# never the ERP with the admin key (integrations/headscale/thinclient_approval.py, its phone paths and its own phone
# token; plan 7911990094, reviewed 7912164769). Removal goes through the same service.
# 3c/3d, agreed for the test site (#225 plan B2): ephemeral nodes, with `node.ephemeral.inactivity_timeout` about one
# shift (10 h, from the deployment profile, `ephemeral_idle`); no server removal at a plain sign-out (the app leaves by
# itself). The test site measures how often a phone locked overnight must join again; the result goes to the owner
# before production.
EPHEMERAL = True
# OWNER-AGENT: 3a (#225) - field checks on Headscale 0.29.8 (plan C6): the key's `id` and `createdAt` in the
# `preauthkey` answer, `preAuthKey.id` and `createdAt` on nodes, the body of `preauthkey/expire`, no key in error text,
# and a node from the key tagged `tag:phone` only and never owned by a person or an admin user.
# OWNER-AGENT: 3b (#225) - the own relay (render.py's `relay` profile value). With the owner: whether test falls back to
# the public relay list when UDP 3478 cannot be opened.
# 3e (#225), for test: the pins are the four root keys the app already trusts; that adds nothing beyond normal
# certificate checks (review 7912164769). The narrower pin (the site certificate's own key) is a production point.
# OWNER-AGENT: 3f (#225) - when the server's public address closes to phones (P191, stage by stage). Nothing here
# changes until then.
# OWNER-AGENT: 3g (#225) - whether Xiaomi, Oppo and Vivo users get the app's one-time "allow background running"
# page. The app holds that page; if the owner wants the list of makers as a setting, add it to app_settings.
# OWNER-AGENT: PN-4 (#225) - the PC tether pairing (QR token or mutual TLS with a PC helper) is not built.


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _settings(log=True):
    """The site's private-network settings (the Devices page's), with the checked phones' values under `phones`; or
    None (also when wrong: logged). The phones' values are checked only here, so a wrong one never hides the Devices
    page."""
    raw = frappe.conf.get('cloud_private_network')
    try:
        config = rules.settings(raw, frappe.conf.get('cloud_features') or {})
        if not config:
            return None
        checked = rules.phones(raw.get('phones'))
    except rules.SettingsError as error:
        if log:
            frappe.log_error(title='private-network: settings', message=str(error))
        return None
    return dict(config, phones=checked) if checked else None


def _config(log=True):
    """The phones' settings with the narrow key service's (`key_service`), or None: without the service phones never
    join, whatever else is set (review of #360, blocking 2)."""
    config = _settings(log)
    if not config:
        return None
    try:
        service = thinclient_approval.service_config(frappe.conf.get('cloud_thinclient_approval'))
    except thinclient_approval.RuleError as error:
        if log:
            frappe.log_error(title='private-network: key service settings', message=str(error))
        return None
    # Without the service's phone token phones never join (plan B1.9).
    return dict(config, key_service=service) if service and service.get('phone_token') else None


def _maker(config):
    return thinclient_approval.Service(config['key_service'])


def _expire(maker, key_id):
    """Expire a key that will not be handed out, by its id. Logs only the service's status code, never the key. A key
    without an id is never acknowledged, so the service expires it about 2 minutes later."""
    if not key_id:
        return
    try:
        maker.expire_phone_key(key_id)
    except Exception as error:  # noqa: BLE001 - the refusal or error that led here goes on regardless
        if getattr(error, 'code', None) == 'unknown_key':
            return  # already expired: a removal at the same moment was first
        frappe.log_error(title='private-network: phone key not expired',
                         message=f'key id {key_id or "-"}: {getattr(error, "code", type(error).__name__)}')


def ready():
    """Whether phones can join on this site (the phones' values and the key service are set and valid); for
    `bootstrap`."""
    return _config(log=False) is not None


def _key_phone():
    """The native sign-in of the app on the key phone this request comes from, or None for any other request."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    from erpnext_drive_integrations.portal import mobile
    binding = mobile.token_binding_now()
    return binding if binding is not None and presence.request_device() == presence_rules.PHONE and \
        mobile.binding_device(binding) == presence_rules.PHONE else None


def _on_record(user):
    """Whether the Employee records let this person be on the private network: one of them Active or, with no record at
    all, only HR or the admin, as in `bootstrap` (owner, 23 December 2026: "With no Employee record, only a manager or HR
    may join"). So a leaver whose user was taken off the record is refused while the user is still enabled."""
    from erpnext_drive_integrations.custom_hr import access
    states = frappe.get_all('Employee', filters={'user_id': user}, pluck='status')
    return 'Active' in states if states else access.is_hr_or_admin(user)


def _allowed(user, values):
    """Whether this person may be on the private network: by their Employee record (`_on_record`) and by a role that may
    join."""
    return _on_record(user) and rules.may_join(frappe.get_roles(user), values['private_network_roles'])


def open_to(user, values):
    """Whether this request's phone can join, for `bootstrap`'s `private_network`: the site is ready, the certificate
    pins are set (the app never joins without them), the request is the key phone's app, the person may join
    (`_allowed`) and the app says that it can (CAN_JOIN_HEADER). `pn_join` checks all but the pins and the header again.
    The header is a statement of the app, no proof: it only keeps a phone that cannot join from being told yes, and with
    the fallback no from holding its calls. It opens nothing and replaces no check; no call is refused without it."""
    if frappe.get_request_header(CAN_JOIN_HEADER) != '1':
        return False
    return bool(values['private_network_pins']) and ready() and _key_phone() is not None and _allowed(user, values)


def _signed_in_still(user, binding, mark, values):
    """Read again after the key's record is committed: the sign-in is live, the person may still join, the key is not
    suspended and still the same (asked from the sign-in service, not the cache). An end of access from here on finds
    the record."""
    from erpnext_drive_integrations.custom_hr import presence, send_token, signin_service
    from erpnext_drive_integrations.portal import mobile
    signin_service.forget_key(user)
    return mobile.active(binding) and _allowed(user, values) and not presence.suspended(user) and \
        send_token.key_mark(user) == mark


def _remover(log=True):
    """The key service with its phone token, for removals; None when the setting is not there, switched off or wrong."""
    try:
        service = thinclient_approval.service_config(frappe.conf.get('cloud_thinclient_approval'))
    except thinclient_approval.RuleError as error:
        if log:
            frappe.log_error(title='private-network: key service settings', message=str(error))
        return None
    return thinclient_approval.Service(service) if service and service.get('phone_token') else None


def count_join(user):
    """This person's join keys asked for today, this one included: an atomic counter in the cache shared by every
    worker (as `phone_requests._count`), so two calls at once can never both pass the day's limit (a count of the
    Activity Log could, under the database's snapshot reads). Every ask counts, also one refused after it."""
    day = frappe.utils.now_datetime().strftime('%Y-%m-%d')
    key = frappe.cache.make_key(f'p241:pn_join:{user}:{day}')
    count = int(frappe.cache.incr(key))
    if count == 1 or frappe.cache.ttl(key) < 0:
        frappe.cache.expire(key, 2 * 24 * 3600)
    return count


def join():
    """The key phone's join key: `key`, `control_url`, `server_address`, `expires_in` (seconds)."""
    from erpnext_drive_integrations.custom_hr import app_settings, presence, send_token
    from erpnext_drive_integrations.custom_hr import presence_rules
    if send_token.in_use():
        send_token.refuse_send_only()
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Please sign in again.', frappe.AuthenticationError)
    values = app_settings.values()
    config = _config()
    if values['private_network'] != 'yes' or not config:
        _refuse('The private network is not switched on for phones here.', 'private_network_off')
    binding = _key_phone()
    if binding is None:
        _refuse('Only the app on the phone that holds your key can ask for this.', presence_rules.PHONE_ONLY,
                frappe.PermissionError)
    # The phone key's signature over this request (P217's signed decision): a copied sign-in token alone gets no key.
    # strict: needed whatever `decision_signature` says, and counts once, with no exception for a kept answer (the join
    # key is never kept for a repeat answer).
    presence.require_signed_decision(presence_rules.APPROVE, strict=True)
    mark = send_token.key_mark(user)  # the enrolled phone key, readable (`key_check_unavailable` otherwise)
    if presence.suspended(user):
        _refuse('Your sign-in key is suspended. HR or the admin will contact you.', 'key_suspended',
                frappe.AuthenticationError)
    if not _allowed(user, values):
        _refuse('The private network is not open to you. The app works as before.', 'private_network_not_allowed',
                frappe.PermissionError)
    seconds = min(values['private_network_key_minutes'] * 60,
                  int((send_token._sign_in_ends_at(binding) - frappe.utils.now_datetime()).total_seconds()))
    if seconds < MIN_SECONDS:
        _refuse('Your sign-in on this phone ends now. Sign in again.', 'sign_in_ending', frappe.AuthenticationError)
    if count_join(user) > values['private_network_joins_per_day']:
        _refuse('Too many connections today. The app works as before and tries again tomorrow.', 'too_many_joins')
    # Recorded before the key is made: no record, no key. A refusal below rolls the record back with the request.
    record = frappe.get_doc({'doctype': 'Activity Log', 'subject': RECORD + NEW, 'operation': '', 'status': 'Success',
                             'user': user, 'content': f'A single-use join key for one phone, valid {seconds} seconds '
                                                      f'(phone key {mark[:12]}; the join key itself is not recorded).'})
    record.insert(ignore_permissions=True)
    maker = _maker(config)
    try:
        key, key_id, created = maker.phone_key(rules.PHONE_TAG, seconds, EPHEMERAL)
    except thinclient_approval.RuleError as error:
        frappe.log_error(title='private-network: phone key not made', message=error.code)
        _refuse('The private network cannot be reached right now. The app works as before.', 'control_unavailable')
    # From here to the answer, any error (the record not updated, the acknowledgement refused) expires the key, and
    # the key is dropped from this frame before the error goes on, in case an error report keeps frame values.
    try:
        if not key_id or not created:
            # A key that could never be traced to its person is not handed out; the refusal rolls the record back.
            _refuse('The private network cannot be reached right now. The app works as before.',
                    'control_unavailable')
        frappe.get_doc({'doctype': KEYS, 'name': _name(key_id, created), 'key_id': key_id, 'user': user,
                        'made_at': created, 'control_server': config['phones']['control_url'], 'phone_key': mark}
                       ).insert(ignore_permissions=True)
        frappe.db.set_value('Activity Log', record.name, 'subject', (RECORD + _name(key_id, created))[:140],
                            update_modified=False)
        # Committed before the acknowledgement: an acknowledged key always has its person on record, even if this
        # request fails afterwards (record, commit, ack, answer).
        frappe.db.commit()
        if not _signed_in_still(user, binding, mark, values):
            _refuse('Your sign-in on this phone ends now. Sign in again.', 'sign_in_ending', frappe.AuthenticationError)
        try:
            maker.ack_phone_key(key_id)
        except thinclient_approval.RuleError as error:
            frappe.log_error(title='private-network: phone key not acknowledged', message=error.code)
            _refuse('The private network cannot be reached right now. The app works as before.',
                    'control_unavailable')
        answer = {'key': key, 'control_url': config['phones']['control_url'],
                  'server_address': config['phones']['server_address'], 'expires_in': seconds}
    except BaseException:
        _expire(maker, key_id)
        key = None  # noqa: F841 - dropped on purpose
        raise
    return answer


def _name(key_id, created):
    return f'{key_id} {created}'


def people(keys):
    """The person each join key was made for, by (key id, createdAt), from Phone Network Key only ({} for none). Both
    must match: a rebuilt control server restarts its key ids (review 7912164769, blocker 3)."""
    names = {_name(i, c): (i, c) for i, c in dict.fromkeys(keys or ()) if i and c}
    if not names:
        return {}
    rows = frappe.get_all(KEYS, filters={'name': ['in', list(names)]}, fields=['name', 'user'])
    return {names[row['name']]: row['user'] for row in rows}


def _rows_of(user, at=None):
    """The person's join keys, newest first, from Phone Network Key only; with `at`, only those made until then."""
    rows = frappe.get_all(KEYS, filters={'user': user, **({'creation': ['<=', at]} if at else {})},
                          fields=['name', 'key_id', 'made_at', 'phone_key'], order_by='creation desc',
                          limit_page_length=0)
    return [r for r in rows if thinclient_approval.KEY_ID.fullmatch(r['key_id'] or '')
            and thinclient_approval.created_at(r['made_at']) == r['made_at']]


def _removals_off():
    """The operator took only `phone_token` out of the key service's setting: phones are turned off on purpose, removals
    with them (SOP thin-client-approval.md, C1.7). A setting that is gone, switched off or wrong is no such decision."""
    raw = frappe.conf.get('cloud_thinclient_approval')
    return isinstance(raw, dict) and bool(raw.get('token')) and raw.get('phone_token') is None


def _has_keys(user):
    return bool(frappe.get_all(KEYS, filters={'user': user}, fields=['name'], limit_page_length=1))


def remove_nodes_later(user, why):
    """3d: queue the removal of the person's phone nodes: now, whatever the caller's request does, and once more after
    its commit, when a `pn_join` running meanwhile can see the change (a user switched off is not visible before).
    Nothing for a person without a join key; never fails the caller's own work (a suspension, a deactivation). The job
    gets the time of the event, so a key the person gets afterwards is left alone."""
    def queue():
        try:
            if user and not _removals_off() and _has_keys(user):
                frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, why=why,
                               at=str(frappe.utils.now_datetime()))
        except Exception:  # noqa: BLE001
            frappe.log_error(title='private-network: phone nodes not queued for removal')
    queue()
    after_commit = getattr(frappe.db, 'after_commit', None)
    if after_commit is not None and hasattr(after_commit, 'add'):
        after_commit.add(queue)


def record_changed(user):
    """The person's Employee record or roles were saved (`send_token.user_changed`, `employee_changed`,
    `employee_deleted`). Decides nothing here: after the commit, never for a save that is rolled back, a job looks at the
    person as they are then (`remove_nodes_job`), so two saves in one request count as their end. The join keys are looked
    for after the commit too: a `pn_join` that did not see this change has recorded its key by then. Never fails the
    caller's own save; a look that is lost normally comes again within a day (`_look_at_everyone`)."""
    def look():
        try:
            if not _removals_off() and _has_keys(user):
                frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, why=RECORD_CHECK)
        except Exception:  # noqa: BLE001
            frappe.log_error(title='private-network: Employee record check not queued')
    try:
        if user:
            frappe.db.after_commit.add(look)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='private-network: Employee record check not queued')


def _look_at_everyone():
    """Once a day, from `retry_removals`: `record_changed` for each enabled user with a join key and no Active Employee
    record, for a change no event told (a lost job, a value written straight to the database). A disabled user is left
    out: their phone nodes went when they were disabled."""
    try:
        if frappe.cache.get_value(LOOKED):
            return
        frappe.cache.set_value(LOOKED, 1, expires_in_sec=24 * 3600)
        people = set(frappe.get_all(KEYS, pluck='user', distinct=True, order_by='user asc', limit_page_length=0))
        if people:
            people -= set(frappe.get_all('Employee', filters={'status': 'Active', 'user_id': ['in', sorted(people)]},
                                         pluck='user_id', limit_page_length=0))
        if people:
            for user in frappe.get_all('User', filters={'enabled': 1, 'name': ['in', sorted(people)]}, pluck='name',
                                       limit_page_length=0):
                record_changed(user)
    except Exception:  # noqa: BLE001 - the removals that wait go on
        frappe.log_error(title='private-network: daily Employee record check failed')


def _mark(rows, now, before):
    """Set (`now`: reason and time) or clear the removal mark of those rows whose mark is `before`."""
    if rows:
        frappe.db.set_value(KEYS, {'name': ['in', [r['name'] for r in rows]], 'removal': before}, now,
                            update_modified=False)


def _clear(rows, before=('is', 'set')):
    _mark(rows, {'removal': None, 'removal_since': None}, before)


def _phone_key_now(user):
    """The mark of the person's enrolled phone key, asked from the sign-in service and not its cache; None when it cannot
    be told now."""
    from erpnext_drive_integrations.custom_hr import send_token, signin_service
    try:
        signin_service.forget_key(user)
        return send_token.key_mark(user)
    except Exception:  # noqa: BLE001 - any refusal: not known, asked again later
        return None


def _remove(maker, user, why, rows):
    """Ask the key service to end these marked keys, in parts of REMOVE_MAX; each finished part loses its mark at once.
    Answers (the removed node ids, None when all is done or what is wrong, whether to stop: the service or the control
    server is down)."""
    from erpnext_drive_integrations.custom_hr import send_token
    if not maker:
        return [], 'no key service', True
    if why == send_token.REKEYED:
        # The enrolment is noticed up to 5 minutes late: the new phone may have joined already. Its keys stay.
        mark = _phone_key_now(user)
        if mark is None:
            return [], 'key_check_unavailable', False
        _clear([r for r in rows if r['phone_key'] == mark], why)
        rows = [r for r in rows if r['phone_key'] != mark]
    gone, problem = [], None
    for start in range(0, len(rows), REMOVE_MAX):
        part = rows[start:start + REMOVE_MAX]
        try:
            removed, failed = maker.remove_phone_nodes([(r['key_id'], r['made_at']) for r in part])
        except thinclient_approval.RuleError as error:
            problem = error.code
            if error.down:
                return gone, problem, True
            continue
        gone += removed
        if failed:
            problem = f'{failed} failed'
        else:
            _clear(part)
    return gone, problem, False


def _log_removed(user, why, content):
    frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{REMOVED} ({why})'[:140], 'operation': '',
                    'status': 'Success', 'user': user, 'content': content}).insert(ignore_permissions=True)


def remove_nodes_job(user, why, at=None):
    """Background job: the key service expires the person's join keys still open, then deletes every `tag:phone` node
    whose join key (id and createdAt) was made for the person until `at`. Also where phones were switched off since:
    their nodes still go. The keys are marked first and committed, and lose the mark when their part is done, so whatever
    stops this job, `retry_removals` goes on. For RECORD_CHECK it first asks `_on_record`, now, and does nothing to a
    person who may stay. Answers how many nodes."""
    if why == RECORD_CHECK:
        frappe.clear_cache(user=user)   # roles kept from before the commit; first, so a join not in `rows` sees the new ones
    rows = [] if _removals_off() else _rows_of(user, at)
    if not rows or (why == RECORD_CHECK and _on_record(user)):
        return 0
    from erpnext_drive_integrations.custom_hr import send_token
    _mark(rows, {'removal': why, 'removal_since': frappe.utils.now_datetime()}, ('is', 'not set'))
    if why != send_token.REKEYED:   # all the person's keys go now: a waiting "new phone" no longer spares any
        _mark(rows, {'removal': why}, send_token.REKEYED)
    frappe.db.commit()
    gone, problem, _ = _remove(_remover(), user, why, rows)
    if problem:
        frappe.log_error(title='private-network: phone nodes not removed', message=f'{why}: {problem}')
    if gone:
        _log_removed(user, why, f'{len(gone)} phone node(s) removed: ' + ', '.join(gone))
    return len(gone)


def retry_removals():
    """Scheduler, every 5 minutes: the removals that are not finished, person by person, the oldest first, until they are
    done; one that cannot be done holds back no other. After REMOVAL_ALERT_HOURS the admin alert inbox says so; the entry
    closes only when nothing waits any more. Once a day it also looks at everyone (`_look_at_everyone`). Answers how many
    keys still wait."""
    if _removals_off():
        return 0
    _look_at_everyone()
    from erpnext_drive_integrations.custom_hr import app_settings
    waiting = {}
    for row in _waiting():
        waiting.setdefault((row['user'], row['removal']), []).append(row)
    maker, problem = _remover(log=False), None
    for (user, why), rows in waiting.items():
        if why == RECORD_CHECK:   # the person may be back on a record since their keys were marked
            try:
                frappe.clear_cache(user=user)
                stays = _on_record(user)
            except Exception:  # noqa: BLE001 - not known now: asked again in 5 minutes, the others go on
                problem = 'employee_record_unknown'
                frappe.log_error(title='private-network: Employee record check failed')
                continue
            if stays:
                _clear(rows, why)
                frappe.db.commit()
                continue
        _, wrong, stop = _remove(maker, user, why, rows)
        problem = wrong or problem
        if not wrong:
            _log_removed(user, why, 'Finished after an earlier try failed.')
        frappe.db.commit()
        if stop:
            break
    left = _waiting() if waiting else []
    if not left:
        app_settings.alert(REMOVAL_ALERT, REMOVAL_TITLE, 'Back to normal.', state='resolved')
    elif frappe.utils.now_datetime() - left[0]['removal_since'] >= datetime.timedelta(hours=REMOVAL_ALERT_HOURS):
        app_settings.alert(REMOVAL_ALERT, REMOVAL_TITLE, 'The server cannot confirm yet that they are off. It tries again '
                           'by itself every 5 minutes, and this alert closes when it is done. The list "Phone Network '
                           f'Key" shows the people, under "Removal waiting (why)". At the last try: {_cause(problem)}',
                           severity='critical')
    return len(left)


def _cause(problem):
    """What stopped a removal, in the admin's words, from `_remove`'s and `retry_removals`' codes."""
    if problem == 'key_check_unavailable':
        return ('The sign-in service did not say which phone is the person\'s now. Check that it runs and that the '
                'person has one phone key there.')
    if problem == 'employee_record_unknown':
        return 'An Employee record or a person\'s roles could not be read. Tell the operator; the Error Log says more.'
    if problem == 'no key service':
        return 'The key service for phones is switched off here, or its setting is missing or wrong. Tell the operator.'
    if str(problem).endswith(' failed'):   # it answered, but e.g. a phone node made by hand names no join key
        return 'Not everything could be ended on the control server. Tell the operator: the key service\'s log says more.'
    return 'The key service or the control server did not answer as it should. Tell the operator to check both.'


def _waiting():
    return frappe.get_all(KEYS, filters={'removal': ['is', 'set']}, order_by='removal_since asc', limit_page_length=0,
                          fields=['name', 'key_id', 'made_at', 'phone_key', 'user', 'removal', 'removal_since'])
