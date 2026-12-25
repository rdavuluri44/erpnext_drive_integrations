"""Updates of the Windows client (P198): a finished build waits here until one administrator approves it on their phone.

There is no signing key on this server, on GitHub or on a computer. The administrator starts the approval on their own
signed-in computer in P364's way (`custom_hr.computer_changes`): the QR code, the page and the fingerprint of today's
phone app. What the phone signs, "value", is a text with the version, a short code of the package, any pause and the
SHA-256 of the exact list. The PCs work out the same text and check the signature by themselves (`rules`), so this server
can hold a list back, but cannot make one.

Which phones count is a list too. The first one is made from the owner's own phone (`first_phones`) and goes into the
config.json of the package; each later one is approved on a phone of the one before it, and travels to the PCs with the
updates. An approval counts for 60 days, on the PCs as well.

`Desktop Release`: the release file of a build. `Desktop Update List`: every list that waited or was approved, with what
the phone sent. Both are written here only, and nothing in them is a right: the PCs check it all again.

Refusal codes: those of P364, and `release_invalid`, `release_trial`, `release_exists`, `release_unknown`,
`release_older`, `release_phones`, `pause_invalid`, `day_invalid`, `product_invalid`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`.
Written with AI assistance (Claude).
"""
import datetime
import json

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import access, admin_phone, presence
from erpnext_drive_integrations.custom_hr import presence_rules
from erpnext_drive_integrations.desktop_updates import rules

RELEASES = 'Desktop Release'
LISTS = 'Desktop Update List'
WAITING, APPROVED = 'Waiting', 'Approved'
KINDS = {rules.RELEASE: 'Update', rules.PHONES: 'Phones'}
ROW = ['name', 'kind', 'state', 'serial', 'based_on', 'list_text', 'approval', 'approved_key', 'approved_by', 'approved_on',
       'change_id']


def _refuse(error):
    presence.refuse(_(str(error)), error.code, frappe.ValidationError)


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def _computer():
    from erpnext_drive_integrations.custom_hr import computer_changes
    return computer_changes.require_admin_computer()


# ---------- what is stored ----------

def _newest(key, lock=False):
    """The newest approved list of a kind (the first list of phones counts as approved), or None. `lock`: until this
    request ends, so that two approvals at the same moment cannot both follow the same list."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        name = frappe.db.get_value(LISTS, {'kind': KINDS[key], 'state': APPROVED}, 'name', order_by='serial desc',
                                   for_update=lock)
        return frappe.db.get_value(LISTS, name, ROW, as_dict=True, for_update=lock) if name else None
    except request_log._busy():
        request_log.in_progress()


def _data(row):
    return json.loads(row.list_text) if row else None


def _phones(lock=False):
    row = _newest(rules.PHONES, lock)
    if not row:
        _refuse(rules.RuleError('No phone counts for updates yet. The owner adds the first one.', 'phones_missing'))
    return row, _data(row)


def _own_key(user):
    """This person's key phone, as the PCs write it."""
    try:
        return rules.plain_key(presence._key_of(user))
    except rules.RuleError as error:
        _refuse(error)


def _serial(*rows):
    """The clock's seconds, and always more than the last one's: a PC never takes a lower serial."""
    return max([int(_utc().timestamp()), *(int(row.serial) + 1 for row in rows if row)])


def _write(doctype, **values):
    doc = frappe.get_doc(dict(values, doctype=doctype))
    doc.flags.field_service = True
    doc.insert(ignore_permissions=True)
    return doc


# ---------- on the computer ----------

def first_phones(product):
    """The owner's own phone is the first that counts: only the owner, on their own signed-in computer. Answers
    `trusted_phones` for the package's config.json and the phone's code. May be made again until the first update is
    approved; after that another phone needs an approval."""
    user, _record = _computer()
    if not access.is_owner():
        presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
    before = _newest(rules.PHONES, lock=True)
    if before and (before.approval or _newest(rules.RELEASE)):
        _refuse(rules.RuleError('There is a list of phones already. Add a phone to it.', 'phones_exist'))
    try:
        data = rules.phones_list(product, _serial(before), [_own_key(user)])
    except rules.RuleError as error:
        _refuse(error)
    _write(LISTS, kind=KINDS[rules.PHONES], state=APPROVED, serial=data['serial'], list_text=rules.written(data).decode(),
           approved_by=user, approved_on=frappe.utils.now_datetime())
    admin_phone.record(user, f'first phone for updates: {rules.phone_code(data["phones"][0])}', '')
    return {'trusted_phones': data, 'code': rules.phone_code(data['phones'][0])}


def add_release(text):
    """The release file of a finished build (`pack build`). It changes nothing on any PC."""
    user, _record = _computer()
    try:
        data = rules.read_release(text)
    except rules.RuleError as error:
        _refuse(error)
    _row, phones = _phones()
    if data['product'] != phones['product']:
        _refuse(rules.RuleError('This build is for another product.', 'product_invalid'))
    known = [rules.digest(row.list_text.encode()) for row in _chain(True)]
    if data['phones'] not in known:
        # A PC installed from it would trust phones that nobody here approved.
        _refuse(rules.RuleError('The phones in this build are not the ones known here.', 'release_phones'))
    kept = frappe.db.get_value(RELEASES, data['version'], ['name', 'release_text'], as_dict=True)
    if kept and json.loads(kept.release_text)['package'] != data['package']:
        _refuse(rules.RuleError('This version is here already, as another package.', 'release_exists'))
    if not kept:
        _write(RELEASES, version=data['version'], code=rules.code(data['package']['sha256']), engine=data['engine'],
               release_text=json.dumps(data, sort_keys=True), added_by=user)
    return {'version': data['version'], 'code': rules.code(data['package']['sha256'])}


def start_release(version, reason, paused=0, false_alarm=0, too_old_after=None, paused_below=None):
    """Ask for the approval of a version: a new one, the same again before its 60 days end, or a pause (`paused`) and its
    end. `paused_below`: another lowest good version, or `none`. Answers P364's code for the phone."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    _row, phones = _phones()
    _require_trusted(user, phones)
    kept = frappe.db.get_value(RELEASES, str(version or ''), 'release_text')
    if not kept:
        _refuse(rules.RuleError('This version is not here. Add its release file first.', 'release_unknown'))
    before = _newest(rules.RELEASE)
    last, paused, false_alarm = _data(before), frappe.utils.cint(paused) == 1, frappe.utils.cint(false_alarm) == 1
    release = json.loads(kept)
    if last and rules.numbers(release['version']) < rules.numbers(last['version']):
        _refuse(rules.RuleError(f'Version {last["version"]} is out. The PCs do not go back.', 'release_older'))
    try:
        if too_old_after:
            too_old_after = datetime.date.fromisoformat(str(too_old_after))
    except ValueError:
        _refuse(rules.RuleError('A day like 2027-01-31 is needed.', 'day_invalid'))
    try:
        below = rules.lowest_good(last, release['version'], paused, false_alarm, paused_below)
        data = rules.release_list(release, _serial(before), _utc(), too_old_after, paused, below)
    except rules.RuleError as error:
        _refuse(error)
    return computer_changes.keep(user, record, rules.PAGE, rules.RELEASE, _short(rules.shown_release(last)) if last else '',
                                 rules.shown_release(data), reason, lambda change: _wait(rules.RELEASE, data, before, change))


def start_phones(reason, add=None, remove=None):
    """Ask for a change of the phones that count: `add` a person's key phone (a System Manager), `remove` a phone by its
    code. A phone that counts now has to approve it; the last one cannot go."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    before, phones = _phones()
    _require_trusted(user, phones)
    keys = list(phones['phones'])
    if remove:
        keys = [key for key in keys if rules.phone_code(key) != str(remove)]
    if add:
        if not access.holds_role(add, access.ADMIN_ROLE) or not frappe.db.get_value('User', add, 'enabled'):
            _refuse(rules.RuleError('Only an administrator\'s phone can count.', 'person_invalid'))
        keys.append(_own_key(add))
    if set(keys) == set(phones['phones']):
        _refuse(rules.RuleError('This changes nothing.', 'nothing_to_change'))
    try:
        data = rules.phones_list(phones['product'], _serial(before), keys, phones)
    except rules.RuleError as error:
        _refuse(error)
    return computer_changes.keep(user, record, rules.PAGE, rules.PHONES, _short(rules.shown_phones(phones)),
                                 rules.shown_phones(data), reason, lambda change: _wait(rules.PHONES, data, before, change))


def _short(shown):
    """What holds now, for the phone: the same text without its last line, the list's SHA-256, which says nothing there."""
    return shown.rsplit('\n', 1)[0]


def _require_trusted(user, phones):
    if _own_key(user) not in phones['phones']:
        _refuse(rules.RuleError('Your phone does not count for updates yet. An administrator whose phone counts adds it.',
                                'phone_not_trusted'))


def _wait(key, data, before, change):
    _write(LISTS, kind=KINDS[key], state=WAITING, serial=data['serial'], based_on=before.name if before else None,
           list_text=rules.written(data).decode(), change_id=change)


def overview():
    """For the administrator's computer: the builds, what is out, the phones that count and the PCs."""
    _computer()
    phones, now = _newest(rules.PHONES), _newest(rules.RELEASE)
    data, trusted = _data(now), (_data(phones) or {}).get('phones', [])
    return {
        'releases': [dict(row) for row in frappe.get_all(RELEASES, fields=['version', 'code', 'engine', 'creation'],
                                                         order_by='creation desc', limit=50)],
        'out': now and dict(version=data['version'], code=rules.code(data['package']['sha256']), issued=data['issued'],
                            expires=data['expires'], paused=bool(data.get('paused')), paused_below=data.get('paused_below'),
                            too_old_after=data.get('too_old_after'), approved_on=str(now.approved_on),
                            # approved on a phone that was removed since: the PCs refuse it until it is approved again
                            phone_removed=now.approved_key not in trusted),
        'phones': [{'code': rules.phone_code(key)} for key in trusted],
        'config': _data(phones),
        'pcs': [dict(row) for row in frappe.get_all('Windows Client', fields=[
            'node_name', 'person', 'update_version', 'update_checked_on', 'update_told_on'], order_by='node_name', limit=500)]}


# ---------- the phone, through custom_hr.computer_changes ----------

def _waiting(change):
    return frappe.db.get_value(LISTS, {'change_id': change, 'state': WAITING}, ROW, as_dict=True)


def about(row):
    """(label, default, range) for the phone's screen. The text itself is the change's value."""
    if not _waiting(row.public_id):
        admin_phone.refuse_changed()
    return _('Updates of the Windows client'), '', None


def approve(row, user, note):
    """The phone sent its approval of this waiting change; the caller has checked the person, the phone, the signature and
    that it is this change. Looks at it as a PC will, then the list is out."""
    waiting = _waiting(row.public_id)
    phones_row, phones = _phones(lock=True)
    before = phones_row if row.setting_key == rules.PHONES else _newest(rules.RELEASE, lock=True)
    if not waiting or waiting.kind != KINDS.get(row.setting_key) or (waiting.based_on or None) != (before.name if before else None):
        admin_phone.refuse_changed()
    signed, _dot, signature = str(frappe.get_request_header(presence_rules.DECISION_HEADER) or '').strip().rpartition('.')
    body = frappe.local.request.get_data()
    data = _data(waiting)
    shown = (rules.shown_phones if row.setting_key == rules.PHONES else rules.shown_release)(data)
    try:
        by = rules.check(signed, signature, body, phones['phones'], row.setting_key, shown)
    except rules.RuleError as error:
        _refuse(error)
    frappe.db.set_value(LISTS, waiting.name, dict(
        state=APPROVED, approval=json.dumps(rules.approval(signed, signature, body)), approved_key=by, approved_by=user,
        approved_on=frappe.utils.now_datetime(), change_id=None))
    admin_phone.record(user, 'approved for the Windows client: ' + _short(shown).replace('\n', ', '), row.reason, note)
    return {'code': 'done', 'page': row.setting_page, 'key': row.setting_key, 'value': row.new_value}


# ---------- the PCs ----------

def _chain(first=False):
    """The approved lists of phones, oldest first; `first`: with the one that lies in config.json."""
    rows = frappe.get_all(LISTS, filters={'kind': KINDS[rules.PHONES], 'state': APPROVED}, fields=ROW, order_by='serial asc')
    # A first list that was made again leads nowhere: only the last one without an approval begins the chain.
    begin = max((i for i, row in enumerate(rows) if not row.approval), default=0)
    return rows[begin:] if first else [row for row in rows[begin:] if row.approval]


def published():
    """The file the PCs read, or None while nothing is approved."""
    row = _newest(rules.RELEASE)
    if not row:
        return None
    return rules.publish(row.list_text.encode(), json.loads(row.approval),
                         [(each.list_text.encode(), json.loads(each.approval)) for each in _chain()])


def purge():
    """Daily: a list nobody approved goes after a day; its change on the computer ended long before."""
    frappe.db.delete(LISTS, {'state': WAITING, 'creation': ['<', frappe.utils.now_datetime() - datetime.timedelta(days=1)]})
