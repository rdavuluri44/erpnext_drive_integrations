"""Updates of the Windows client and of the thin client (P198): a finished build waits here until one administrator approves it on their phone.

There is no signing key on this server, on GitHub or on a computer. The administrator starts the approval on their own
signed-in computer in P364's way (`custom_hr.computer_changes`): the QR code, the page and the fingerprint of today's
phone app. What the phone signs, "value", is a text with the version, a short code of the package, any pause and the
SHA-256 of the exact list. The PCs work out the same text and check the signature by themselves (`rules`), so this server
can hold a list back, but cannot make one.

Which phones count is a list too. The first one is made from the owner's own phone (`first_phones`) and goes into the
config.json of the package; each later one is approved on a phone of the one before it, and travels to the PCs with the
updates. An approval counts for 60 days, on the PCs as well.

Every call names its product, and `products` holds what differs. Each product has its own builds, phones and chain; a row's
`product` decides which, and nothing of one is read for the other. A product that is off is refused everywhere.

`Desktop Release`: the release file of a build. `Desktop Update List`: every list that waited or was approved, with what
the phone sent. Both are written here only, and nothing in them is a right: the PCs check it all again.

Refusal codes: those of P364, and `release_invalid`, `release_trial`, `release_exists`, `release_unknown`,
`release_older`, `release_phones`, `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`, `product_off`,
`field_not_possible`, `phones_invalid`, `phones_exist`, `phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`.
Written with AI assistance (Claude).
"""
import datetime
import json
import os
import tempfile

import frappe
from frappe import _

from erpnext_drive_integrations.custom_hr import access, admin_phone, administrators, ownership, presence
from erpnext_drive_integrations.custom_hr import presence_rules
from erpnext_drive_integrations.desktop_updates import products, rules

RELEASES = 'Desktop Release'
LISTS = 'Desktop Update List'
WAITING, APPROVED = 'Waiting', 'Approved'
KINDS = {rules.RELEASE: 'Update', rules.PHONES: 'Phones'}
# What the phone signs lies on a public server afterwards. So the signed request has this for its reason, always the same;
# what the administrator typed stays in `Desktop Update List` and the Activity Log.
REASON = 'Approval of updates'
FOLDER = 'desktop_updates_folder'     # site config: where `write_published` puts the lists; not set: off
NAME = 'desktop_updates_product'      # site config: `product` in the Windows client's config.json; not set: made of its shown name
ROW = ['name', 'product', 'kind', 'reason', 'state', 'serial', 'based_on', 'list_text', 'approval', 'approved_key', 'approved_by', 'approved_on',
       'change_id', 'people']


def _refuse(error):
    presence.refuse(_(str(error)), error.code, frappe.ValidationError)


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def _computer():
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = computer_changes.require_admin_computer()
    _may(user)
    return user, record


# ---------- whose phone it is ----------

def _administrators():
    """The administrators who can act now: enabled and not paused."""
    state = ownership.current()
    if state is not None:
        return administrators.active(state)
    return [user for user in administrators.holders() if frappe.db.get_value('User', user, 'enabled')]


def _may(user):
    """A key in the list gives nothing by itself: the person must be an administrator now, on the computer and on the phone."""
    if administrators.paused(user):
        administrators.refuse('admin_paused', frappe.AuthenticationError)
    if user not in _administrators():
        presence.refuse(_('Only the admin can do this.'), 'not_allowed', frappe.PermissionError)


def _phones_of_administrators():
    """{phone key: person} of everyone who can act now. Someone without a phone is left out; a sign-in service that does not
    answer is a refusal, never "nobody"."""
    found = {}
    for user in _administrators():
        if administrators._phone_ready(user):
            found[_own_key(user)] = user
    return found


def _nobody_left(phones):
    present = _phones_of_administrators()
    if any(key in present for key in phones['phones']):
        _refuse(rules.RuleError('There is a list of phones already. Add a phone to it.', 'phones_exist'))


def _product(key):
    found = products.ALL.get(key) if isinstance(key, str) else None
    if not found:
        _refuse(rules.RuleError('Say which product: ' + ' or '.join(products.ALL) + '.', 'product_unknown'))
    if not found.on:
        _refuse(rules.RuleError('Updates of this product are not switched on yet.', 'product_off'))
    return found


# ---------- what is stored ----------

def _newest(product, key, lock=False):
    """The newest approved list of a product and a kind (the first list of phones counts as approved), or None. `lock`: until this
    request ends, so that two approvals at the same moment cannot both follow the same list."""
    from erpnext_drive_integrations.custom_hr import request_log
    try:
        name = frappe.db.get_value(LISTS, {'product': product.key, 'kind': KINDS[key], 'state': APPROVED}, 'name', order_by='serial desc',
                                   for_update=lock)
        return frappe.db.get_value(LISTS, name, ROW, as_dict=True, for_update=lock) if name else None
    except request_log._busy():
        request_log.in_progress()


def _data(row):
    return json.loads(row.list_text) if row else None


def _phones(product, lock=False):
    row = _newest(product, rules.PHONES, lock)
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

def first_phones(product, name=None):
    """The owner's own phone is the first that counts for this product: only the owner, on their own signed-in computer. Answers
    `trusted_phones` for the product's settings and the phone's code. `name`: the Windows client's `product` in config.json;
    without it the one of the list before, of the site config, or made of the shown name. The thin client's is fixed. May be
    made again until the first update is approved; after that another phone needs an approval."""
    user, _record = _computer()
    product = _product(product)
    if not access.is_owner():
        presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
    before = _newest(product, rules.PHONES, lock=True)
    name = (name or product.name or (_data(before) or {}).get('product') or frappe.conf.get(NAME)
            or rules.product_name(presence.setting('windows_client_name')))
    if not product.takes_name(name):
        _refuse(rules.RuleError('A product name is needed, as in config.json.', 'product_invalid'))
    if before and (before.approval or _newest(product, rules.RELEASE)):
        _refuse(rules.RuleError('There is a list of phones already. Add a phone to it.', 'phones_exist'))
    try:
        data = rules.phones_list(name, _serial(before), [_own_key(user)])
    except rules.RuleError as error:
        _refuse(error)
    _write(LISTS, product=product.key, kind=KINDS[rules.PHONES], state=APPROVED, serial=data['serial'], list_text=rules.written(data).decode(),
           approved_by=user, approved_on=frappe.utils.now_datetime(), people=_named(None, data, {data['phones'][0]: user}))
    admin_phone.record(user, f'first phone for updates of {product.called}: {rules.phone_code(data["phones"][0])}', '')
    return {'trusted_phones': data, 'code': rules.phone_code(data['phones'][0])}


def restart_phones(product, reason):
    """Every phone that counts is lost: the owner, who is an administrator too, asks for a list that begins again with their
    own phone, and approves it on that phone. Refused while one phone in the list belongs to an administrator who can act.
    The old lists stay in the records. No PC takes the new list by itself: each needs a new setup file with the new
    `trusted_phones`, which this answers beside P364's code; they count once the phone has approved."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    if not access.is_owner():
        presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
    before, phones = _phones(product)
    _nobody_left(phones)
    try:
        data = rules.phones_list(phones['product'], _serial(before, _newest(product, rules.RELEASE)), [_own_key(user)])
    except rules.RuleError as error:
        _refuse(error)
    reason = computer_changes.typed_reason(reason)
    answer = computer_changes.keep(user, record, rules.PAGE, rules.PHONES, _short(rules.shown_phones(phones)),
                                   rules.shown_phones(data), REASON,
                                   lambda change: _wait(product, rules.PHONES, data, before, reason, change,
                                                        _named(None, data, {data['phones'][0]: user})))
    return dict(answer, trusted_phones=data)


def add_release(product, text):
    """The release file of a finished build. It changes nothing on any PC."""
    user, _record = _computer()
    product = _product(product)
    try:
        data = rules.read_release(text, product)
    except rules.RuleError as error:
        _refuse(error)
    _row, phones = _phones(product)
    if data['product'] != phones['product']:
        _refuse(rules.RuleError('This build is for another product.', 'product_invalid'))
    _known_phones(product, data)
    kept = frappe.db.get_value(RELEASES, {'product': product.key, 'version': data['version']}, ['name', 'release_text'], as_dict=True)
    if kept and json.loads(kept.release_text)['package'] != data['package']:
        _refuse(rules.RuleError('This version is here already, as another package.', 'release_exists'))
    if not kept:
        _write(RELEASES, product=product.key, version=data['version'], code=rules.code(data['package']['sha256']), engine=data['engine'],
               release_text=json.dumps(data, sort_keys=True), added_by=user)
    return {'product': product.key, 'version': data['version'], 'code': rules.code(data['package']['sha256'])}


def _known_phones(product, release):
    if release['phones'] not in [rules.digest(row.list_text.encode()) for row in _chain(product, True)]:
        # A PC installed from it would trust phones that nobody here approved.
        _refuse(rules.RuleError('The phones in this build are not the ones known here.', 'release_phones'))


def start_release(product, version, reason, paused=0, false_alarm=0, too_old_after=None, paused_below=None):
    """Ask for the approval of a version: a new one, the same again before its 60 days end, or a pause (`paused`) and its
    end. `paused_below`: another lowest good version, or `none`. Answers P364's code for the phone."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    phones_row, phones = _phones(product)
    _require_trusted(user, phones)
    kept = frappe.db.get_value(RELEASES, {'product': product.key, 'version': str(version or '')}, 'release_text')
    if not kept:
        _refuse(rules.RuleError('This version is not here. Add its release file first.', 'release_unknown'))
    before = _newest(product, rules.RELEASE)
    last, paused, false_alarm = _data(before), frappe.utils.cint(paused) == 1, frappe.utils.cint(false_alarm) == 1
    release = json.loads(kept)
    _known_phones(product, release)     # not one from before a new beginning
    if last and rules.numbers(release['version']) < rules.numbers(last['version']):
        _refuse(rules.RuleError(f'Version {last["version"]} is out. The PCs do not go back.', 'release_older'))
    try:
        if too_old_after:
            too_old_after = datetime.date.fromisoformat(str(too_old_after))
    except ValueError:
        _refuse(rules.RuleError('A day like 2027-01-31 is needed.', 'day_invalid'))
    try:
        below = rules.lowest_good(last, release['version'], paused, false_alarm, paused_below)
        data = rules.release_list(release, _serial(before, phones_row), _utc(), too_old_after, paused, below)
    except rules.RuleError as error:
        _refuse(error)
    if ({'too_old_after', 'paused', 'paused_below'} & set(data)) - product.fields:
        _refuse(rules.RuleError('This product cannot do that. Its computers would refuse the list.', 'field_not_possible'))
    reason = computer_changes.typed_reason(reason)
    return computer_changes.keep(user, record, rules.PAGE, rules.RELEASE, _short(rules.shown_release(last)) if last else '',
                                 rules.shown_release(data), REASON,
                                 lambda change: _wait(product, rules.RELEASE, data, before, reason, change))


def start_phones(product, reason, add=None, remove=None):
    """Ask for a change of the phones that count: `add` a person's key phone (a System Manager), `remove` a phone by its
    code. A phone that counts now has to approve it; the last one cannot go."""
    from erpnext_drive_integrations.custom_hr import computer_changes
    user, record = _computer()
    product = _product(product)
    before, phones = _phones(product)
    _require_trusted(user, phones)
    keys, new = list(phones['phones']), {}
    if remove:
        keys = [key for key in keys if rules.phone_code(key) != str(remove)]
    if add:
        if add not in _administrators():
            _refuse(rules.RuleError('Only an administrator\'s phone can count.', 'person_invalid'))
        new = {_own_key(add): add}
        keys += new
    if set(keys) == set(phones['phones']):
        _refuse(rules.RuleError('This changes nothing.', 'nothing_to_change'))
    try:
        data = rules.phones_list(phones['product'], _serial(before), keys, phones)
    except rules.RuleError as error:
        _refuse(error)
    reason = computer_changes.typed_reason(reason)
    return computer_changes.keep(user, record, rules.PAGE, rules.PHONES, _short(rules.shown_phones(phones)),
                                 rules.shown_phones(data), REASON,
                                 lambda change: _wait(product, rules.PHONES, data, before, reason, change, _named(before, data, new)))


def _short(shown):
    """What holds now, for the phone: the same text without its last line, the list's SHA-256, which says nothing there."""
    return shown.rsplit('\n', 1)[0]


def _people(row):
    """{phone code: person} of a list of phones: whose phone each was when it came on. Only for the names people read, also after the
    person has left; it gives no right. It lies in the list's own record, never in what the PCs or the public get."""
    try:
        kept = json.loads((row and row.people) or '{}')
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _named(before, data, found):
    """The names for a new list: those of the list before and {phone key: person} that are new, for the phones in it."""
    kept = dict(_people(before), **{rules.phone_code(key): user for key, user in found.items()})
    codes = [rules.phone_code(key) for key in data['phones']]
    return json.dumps({code: kept[code] for code in codes if code in kept}, sort_keys=True)


def _require_trusted(user, phones):
    if _own_key(user) not in phones['phones']:
        _refuse(rules.RuleError('Your phone does not count for updates yet. An administrator whose phone counts adds it.',
                                'phone_not_trusted'))


def _wait(product, key, data, before, reason, change, people=None):
    _write(LISTS, product=product.key, kind=KINDS[key], reason=reason, state=WAITING, serial=data['serial'], based_on=before.name if before else None,
           list_text=rules.written(data).decode(), change_id=change, people=people)


def overview(product):
    """For the administrator's computer, one product: the builds, what is out, the phones that count and those that could; the
    PCs and the shown name for the Windows client only."""
    user, _record = _computer()
    product = _product(product)
    phones, now = _newest(product, rules.PHONES), _out(product)
    data, trusted, people = _data(now), (_data(phones) or {}).get('phones', []), _people(phones)
    known = [rules.digest(row.list_text.encode()) for row in _chain(product, True)]
    try:
        present = _phones_of_administrators()
    except frappe.ValidationError:      # the sign-in service does not answer: whose phone it is is not known now
        frappe.local.response.pop('code', None)
        present = None

    def whose(key):
        return (present or {}).get(key) or people.get(rules.phone_code(key))
    builds = [(json.loads(row.release_text), row) for row in frappe.get_all(
        RELEASES, filters={'product': product.key}, order_by='creation desc', limit=50, fields=['engine', 'creation', 'release_text'])]
    return {
        'product': product.key,
        'you': {'owner': bool(access.is_owner()),
                'phone': next((rules.phone_code(key) for key, who in (present or {}).items() if who == user), None)},
        # no phone on the list belongs to anybody who can act: only the owner can begin again (`restart_phones`)
        'lost': bool(trusted) and present is not None and not any(key in present for key in trusted),
        'name': presence.setting('windows_client_name') if product is products.WINDOWS else None,
        # known: whether it trusts phones known here; `start_release` refuses the others
        # version and code come out of the text that `start_release` makes the list of, so what is shown is what is signed
        'releases': [{'version': build['version'], 'code': rules.code(build['package']['sha256']), 'engine': row.engine,
                      'creation': row.creation, 'known': build['phones'] in known} for build, row in builds],
        'out': now and dict(version=data['version'], code=rules.code(data['package']['sha256']), issued=data['issued'],
                            expires=data['expires'], paused=bool(data.get('paused')), paused_below=data.get('paused_below'),
                            too_old_after=data.get('too_old_after'), approved_on=str(now.approved_on),
                            # approved on a phone that was removed since: the PCs refuse it until it is approved again
                            phone_removed=now.approved_key not in trusted, **_ending(data['expires'])),
        # administrator: whether it belongs to an administrator who can act; None: not known now
        # name: None when nobody knows whose it is
        'phones': [{'code': rules.phone_code(key), 'user': (present or {}).get(key), 'name': whose(key) and ownership.full_name(whose(key)),
                    'administrator': None if present is None else key in present} for key in trusted],
        # the administrators whose key phone does not count yet, without the person who asks
        'others': [{'user': who, 'name': ownership.full_name(who), 'code': rules.phone_code(key)}
                   for key, who in (present or {}).items() if key not in trusted and who != user],
        'config': _data(phones),
        'pcs': [dict(row) for row in frappe.get_all('Windows Client', fields=[
            'node_name', 'person', 'update_version', 'update_checked_on', 'update_told_on'], order_by='node_name', limit=500)] if product is products.WINDOWS else []}


def _ending(expires):
    """Whether the approval is over, and whether it ends within the days of the administrators' setting; by the server's clock."""
    left = datetime.datetime.strptime(expires, '%Y-%m-%dT%H:%M:%S%z') - _utc()
    over = left <= datetime.timedelta(0)
    return {'over': over, 'ending': not over and left <= datetime.timedelta(days=int(presence.setting('update_approval_remind_days')))}


# ---------- the phone, through custom_hr.computer_changes ----------

def _waiting(change):
    return frappe.db.get_value(LISTS, {'change_id': change, 'state': WAITING}, ROW, as_dict=True)


def about(row):
    """(label, default, range) for the phone's screen. The text itself is the change's value."""
    waiting = _waiting(row.public_id)
    if not waiting:
        admin_phone.refuse_changed()
    return _(_product(waiting.product).label), '', None


def approve(row, user, note):
    """The phone sent its approval of this waiting change; the caller has checked the person, the phone, the signature and
    that it is this change. Looks at it as a PC will, then the list is out."""
    _may(user)
    waiting = _waiting(row.public_id)
    if not waiting:
        admin_phone.refuse_changed()
    product = _product(waiting.product)
    phones_row, phones = _phones(product, lock=True)
    before = phones_row if row.setting_key == rules.PHONES else _newest(product, rules.RELEASE, lock=True)
    if waiting.kind != KINDS.get(row.setting_key) or (waiting.based_on or None) != (before.name if before else None):
        admin_phone.refuse_changed()
    keys, data = phones['phones'], _data(waiting)
    if _begins(waiting):
        if not access.is_owner():
            presence.refuse(_('Only the owner can do this.'), 'owner_only', frappe.PermissionError)
        _nobody_left(phones)
        keys = data['phones']       # the owner's own new phone: it proves that the key in the list is this phone's
    elif waiting.kind == KINDS[rules.RELEASE] and int(waiting.serial) <= _begun(product):
        admin_phone.refuse_changed()
    signed, _dot, signature = str(frappe.get_request_header(presence_rules.DECISION_HEADER) or '').strip().rpartition('.')
    body = frappe.local.request.get_data()
    if data['product'] != phones['product']:
        admin_phone.refuse_changed()
    shown = (rules.shown_phones if row.setting_key == rules.PHONES else rules.shown_release)(data)
    try:
        by = rules.check(signed, signature, body, keys, row.setting_key, shown)
    except rules.RuleError as error:
        _refuse(error)
    frappe.db.set_value(LISTS, waiting.name, dict(
        state=APPROVED, approval=json.dumps(rules.approval(signed, signature, body)), approved_key=by, approved_by=user,
        approved_on=frappe.utils.now_datetime(), change_id=None))
    admin_phone.record(user, f'approved for {product.called}: ' + _short(shown).replace('\n', ', '), waiting.reason, note)
    return {'code': 'done', 'page': row.setting_page, 'key': row.setting_key, 'value': row.new_value}


# ---------- the PCs ----------

def _chain(product, first=False):
    """The approved lists of phones of a product, oldest first; `first`: with the one that lies in config.json."""
    rows = frappe.get_all(LISTS, filters={'product': product.key, 'kind': KINDS[rules.PHONES], 'state': APPROVED}, fields=ROW, order_by='serial asc')
    # Only the last list that follows none begins the chain; those before it lead nowhere.
    begin = max((i for i, row in enumerate(rows) if _begins(row)), default=0)
    return rows[begin if first else begin + 1:]


def _begins(row):
    return row.kind == KINDS[rules.PHONES] and 'prev' not in _data(row)


def _begun(product):
    """The serial of the list of phones that begins the chain."""
    return int(next(iter(_chain(product, True)), {'serial': 0})['serial'])


def _out(product):
    """The approved update that is out, or None; one from before a new beginning was approved by phones that are lost."""
    row = _newest(product, rules.RELEASE)
    return row if row and int(row.serial) > _begun(product) else None


def published(product):
    """The file this product's computers read, or None while nothing is approved, or for a product that is off or unknown."""
    product = products.ALL.get(product) if isinstance(product, str) else None
    row = _out(product) if product and product.on else None
    if not row:
        return None
    return rules.publish(row.list_text.encode(), json.loads(row.approval),
                         [(each.list_text.encode(), json.loads(each.approval)) for each in _chain(product)])


def for_administrator(product):
    """`published`, for an administrator's computer only: the file names the approver."""
    _computer()
    return published(product)


def write_published():
    """For the server itself, `bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published`, by
    a timer: puts each product's approved list into `<desktop_updates_folder>/<product>/`, in one step, and only when it
    changed. The folder is the update server's, or is copied there. Off while the site config does not name it. A list is
    never taken away. Answers what was done, never what is in a list."""
    folder = frappe.conf.get(FOLDER)
    if not folder:
        return {'state': 'off'}
    if not os.path.isabs(folder):
        raise ValueError(f'{FOLDER} in the site config needs a whole path')
    if not os.path.isdir(folder):
        raise FileNotFoundError(f'the folder of {FOLDER} in the site config is not there')
    done = {'state': 'on'}
    for product in products.ALL.values():
        if product.on:
            data = published(product.key)
            done[product.key] = _put(os.path.join(folder, product.key), product.file, data) if data else 'nothing approved'
    return done


def _put(folder, name, data):
    path = os.path.join(folder, name)
    if os.path.exists(path):
        with open(path, 'rb') as file:
            if file.read() == data:
                return 'the same'
    os.makedirs(folder, mode=0o755, exist_ok=True)
    handle, work = tempfile.mkstemp(prefix='.' + name, dir=folder)
    try:
        with os.fdopen(handle, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(work, 0o644)       # the update server reads it as another user
        os.replace(work, path)
    except BaseException:
        os.unlink(work)
        raise
    return 'written'


def approvals_ending():
    """[(product, version, the end as in the list)] of what is out and has to be approved again soon, or had to be."""
    found = []
    for product in products.ALL.values():
        data = _data(_out(product)) if product.on else None
        if data:
            state = _ending(data['expires'])
            if state['ending'] or state['over']:
                found.append((product, data['version'], data['expires']))
    return found


def phones_without_administrator():
    """[(product, phone code, person or None, why)] of the phones that count and belong to nobody who can act now. why: `left` (no
    administrator any more), `paused`, `replaced` (an administrator with another phone, or none, now), `unknown` (whose it was)."""
    lists = [(product.key, _newest(product, rules.PHONES)) for product in products.ALL.values() if product.on]
    if not any(row for _key, row in lists):
        return []
    present, able = _phones_of_administrators(), _administrators()

    def why(user):
        if not user:
            return 'unknown'
        return 'replaced' if user in able else 'paused' if administrators.paused(user) else 'left'
    gone = [(key, rules.phone_code(phone), _people(row)) for key, row in lists if row for phone in _data(row)['phones'] if phone not in present]
    return [(key, code, people.get(code), why(people.get(code))) for key, code, people in gone]


def purge():
    """Daily: a list nobody approved goes after a day; its change on the computer ended long before."""
    frappe.db.delete(LISTS, {'state': WAITING, 'creation': ['<', frappe.utils.now_datetime() - datetime.timedelta(days=1)]})
