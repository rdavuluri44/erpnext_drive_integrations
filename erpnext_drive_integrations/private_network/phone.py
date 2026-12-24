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
gets no key), the enrolled phone key readable, a key not suspended, and, when `private_network_roles` names roles, a
person with one of them. At most `private_network_joins_per_day` keys per person a day, counted for each
person in an atomic cache counter (every ask counts), and recorded **before** the key is made (a record that cannot be written makes no
key; a key the service returns without an id is expired and refused; any error between making the key and
returning it expires it). The key is
single-use, tagged `tag:phone`, valid for `private_network_key_minutes` but never past the phone sign-in's own end; the
server returns it once and keeps only its id, in the Activity Log (`private-network: phone key <id>`, the person as its
user), so the Devices list can name the person a phone node belongs to. The control server's API key never leaves the
server; a log line names only the service's status code, never the key.

**Removal (3d):** when the person's sessions are all ended (a key suspension, an away-today incident, the admin's
`person_block`), the user disabled or the Employee no longer Active, or a new phone key, a job deletes
every `tag:phone` node whose join key was made for that person (`remove_nodes_later`, from `send_token.end`).

Refusal codes (beside the sentence, `request_log.refuse`): `private_network_off`, `phone_only`, the signature's
(`signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`,
`decision_too_old`), `key_check_unavailable`, `key_suspended`, `private_network_not_allowed`, `too_many_joins`,
`sign_in_ending`, `control_unavailable`; `send_only` under a send-only token.
"""
import frappe

from erpnext_drive_integrations.private_network import headscale, rules, thinclient_approval

RECORD = 'private-network: phone key '
NEW = 'new'  # the record's id until the control server has made the key
REMOVED = 'private-network: phone nodes removed'
JOB = 'erpnext_drive_integrations.private_network.phone.remove_nodes_job'
MIN_SECONDS = 60  # a key shorter than this is useless: the sign-in ends first (`sign_in_ending`)
# 3c (#225), decided by the owner on 14 December 2026: only a narrow key service on the Headscale host mints the key,
# never the ERP with the admin key. Built so that only that service makes it, as P234 does for thin clients (integrations/headscale/thinclient_approval.py holds
# the control server's API key; the ERP holds only the service's token). The service's side of `/phone-key` (a
# single-use, ephemeral `tag:phone` key for at most 60 minutes, its id in the answer) and `/phone-key-expire` is not
# built yet: until it is, the service refuses and `pn_join` answers `control_unavailable`. Node removal
# (`remove_nodes_job`) still uses the Devices page's settings and moves to the service at switch-on too.
# OWNER-AGENT: 3c/3d (#225) - the join key makes an ephemeral node, as the app expects (pn/pn.go: the node is kept
# across locks on the phone and the control server removes it after `node.ephemeral.inactivity_timeout`, 30 min, of
# silence; the app then asks for a new key). Each such rejoin uses one of `private_network_joins_per_day` (default 6):
# a phone often silent for more than 30 minutes (Android's background limits) can reach the limit. Either raise the
# limit, lengthen the inactivity timeout, or set EPHEMERAL False (nodes kept until removed; removal below covers the
# leaver). Also to decide: whether nodes are removed on the server at a plain sign-out too (today the app leaves by
# itself, and the node goes after 30 min of silence).
EPHEMERAL = True
# OWNER-AGENT: 3a (#225) - the control server is Headscale at the pin of integrations/headscale/compose.yml (v0.29.8
# when this was written); this module's removal uses its REST calls `node`, `user` and `DELETE node/{id}`, and the
# key service will use `preauthkey` and `preauthkey/expire`. Check on that version that `preauthkey` answers the key's
# `id`, every node carries `preAuthKey.id` (the person behind a phone node and its removal depend on it), the body of
# `preauthkey/expire`, and that Headscale's error text never holds a key.
# OWNER-AGENT: 3b (#225) - before `private_network` goes on: the own relay on (`derp.server.enabled: true` with its
# STUN port) and the public relay list empty (`derp.urls: []`) in integrations/headscale/config.yaml.template, which
# still says "the trial uses the public relay list". Not changed here: it is the control server's deployment.
# OWNER-AGENT: 3e (#225) - which public key of the control server's certificate (and which spare) the app pins, and
# how it is rotated. The app carries the pins itself; nothing is served from here.
# OWNER-AGENT: 3f (#225) - when the server's public address closes to phones (P191, stage by stage). Nothing here
# changes until then.
# OWNER-AGENT: 3g (#225) - whether Xiaomi, Oppo and Vivo users get the app's one-time "allow background running"
# page. The app holds that page; if the owner wants the list of makers as a setting, add it to app_settings.
# OWNER-AGENT: PN-4 (#225) - the PC tether pairing (QR token or mutual TLS with a PC helper) is not built.


def _refuse(message, code, exc=None):
    from erpnext_drive_integrations.custom_hr import request_log
    request_log.refuse(message, code, exc or frappe.ValidationError)


def _client(config):
    return headscale.Headscale(config)


def _settings(log=True, phones=True):
    """The site's private-network settings (the Devices page's), with the checked phones' values under `phones`; or
    None (also when wrong: logged). `phones=False`: the settings alone, without needing the phones' values (the removal
    of nodes). The phones' values are checked only here, so a wrong one never hides the Devices page."""
    raw = frappe.conf.get('cloud_private_network')
    try:
        config = rules.settings(raw, frappe.conf.get('cloud_features') or {})
        if not config or not phones:
            return config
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
    return dict(config, key_service=service) if service else None


def _maker(config):
    return thinclient_approval.Service(config['key_service'])


def _expire(maker, key_id, key):
    """Expire a key that will not be handed out. Logs only the service's status code, never the key."""
    try:
        maker.expire_phone_key(key_id, key)
    except Exception as error:  # noqa: BLE001 - the refusal or error that led here goes on regardless
        frappe.log_error(title='private-network: phone key not expired',
                         message=f'key id {key_id or "-"}: {getattr(error, "code", type(error).__name__)}')


def ready():
    """Whether phones can join on this site (the phones' values and the key service are set and valid); for
    `bootstrap`."""
    return _config(log=False) is not None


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
    from erpnext_drive_integrations.portal import mobile
    if send_token.in_use():
        send_token.refuse_send_only()
    user = frappe.session.user
    if user == 'Guest':
        frappe.throw('Please sign in again.', frappe.AuthenticationError)
    values = app_settings.values()
    config = _config()
    if values['private_network'] != 'yes' or not config:
        _refuse('The private network is not switched on for phones here.', 'private_network_off')
    binding = mobile.token_binding_now()
    if binding is None or presence.request_device() != presence_rules.PHONE or \
            mobile.binding_device(binding) != presence_rules.PHONE:
        _refuse('Only the app on the phone that holds your key can ask for this.', presence_rules.PHONE_ONLY,
                frappe.PermissionError)
    # The phone key's signature over this request (P217's signed decision): a copied sign-in token alone gets no key.
    # strict: counts once, with no exception for a kept answer (the join key is never kept for a repeat answer).
    presence.require_signed_decision(presence_rules.APPROVE, strict=True)
    mark = send_token.key_mark(user)  # the enrolled phone key, readable (`key_check_unavailable` otherwise)
    if presence.suspended(user):
        _refuse('Your sign-in key is suspended. HR or the admin will contact you.', 'key_suspended',
                frappe.AuthenticationError)
    if not rules.may_join(frappe.get_roles(user), values['private_network_roles']):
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
        key, key_id = maker.phone_key(rules.PHONE_TAG, seconds, EPHEMERAL)
    except thinclient_approval.RuleError as error:
        frappe.log_error(title='private-network: phone key not made', message=error.code)
        _refuse('The private network cannot be reached right now. The app works as before.', 'control_unavailable')
    # From here to the answer, any error (a key without its id, the record not updated) expires the key, and the
    # key is dropped from this frame before the error goes on, in case an error report keeps frame values.
    try:
        if not key_id:
            # A key that could never be traced to its person is not handed out; the refusal rolls the record back.
            _refuse('The private network cannot be reached right now. The app works as before.',
                    'control_unavailable')
        frappe.db.set_value('Activity Log', record.name, 'subject', (RECORD + key_id)[:140], update_modified=False)
        answer = {'key': key, 'control_url': config['phones']['control_url'],
                  'server_address': config['phones']['server_address'], 'expires_in': seconds}
    except BaseException:
        _expire(maker, key_id, key)
        key = None  # noqa: F841 - dropped on purpose
        raise
    return answer


def people(key_ids):
    """The person each join key was made for, by key id, from the Activity Log ({} for none)."""
    subjects = [RECORD + i for i in dict.fromkeys(key_ids or ()) if i]
    if not subjects:
        return {}
    rows = frappe.get_all('Activity Log', filters={'subject': ['in', subjects]}, fields=['subject', 'user'])
    return {row['subject'][len(RECORD):]: row['user'] for row in rows}


def remove_nodes_later(user, why):
    """3d: queue the removal of the person's phone nodes. Nothing when phones do not join on this site; never fails
    the caller's own work (a suspension, the kill switch, a deactivation)."""
    try:
        if user and _settings(log=False, phones=False):
            frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, why=why)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='private-network: phone nodes not queued for removal')


def remove_nodes_job(user, why):
    """Background job: delete every `tag:phone` node whose join key was made for the person. Answers how many."""
    config = _settings(phones=False)  # also where phones were switched off since: their nodes still go
    if not config:
        return 0
    client = _client(config)
    try:
        rows = [r for r in rules.devices(client.nodes()) if rules.PHONE_TAG in r['tags'] and r['key_id']]
        who = people([r['key_id'] for r in rows])
    except headscale.HeadscaleError as error:
        frappe.log_error(title='private-network: phone nodes not removed', message=f'{why}: {error}')
        return 0
    gone, failed = [], []
    for row in (r for r in rows if who.get(r['key_id']) == user):
        try:
            client.delete(row['id'])
            gone.append(row)
        except headscale.HeadscaleError as error:  # the others still go; the failed ones are named
            failed.append(f'node {row["id"]}: {error}')
    if failed:
        frappe.log_error(title='private-network: phone nodes not removed', message=f'{why}: ' + '; '.join(failed))
    if gone:
        frappe.get_doc({'doctype': 'Activity Log', 'subject': f'{REMOVED} ({why})'[:140], 'operation': '',
                        'status': 'Success', 'user': user,
                        'content': f'{len(gone)} phone node(s) removed: ' + ', '.join(r['id'] for r in gone)}
                       ).insert(ignore_permissions=True)
    return len(gone)
