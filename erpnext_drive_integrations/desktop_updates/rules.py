"""Updates of the Windows client and the thin client (`products`), approved on an administrator's phone (P198): the lists, the text the phone shows, and
the check of the phone's approval. No Frappe here.

The PC trusts nothing the ERP says. It works out the same text from the list by itself, and takes the list only when a
phone it knows signed exactly that text. The same rules in Go: integrations/desktop-client/update/internal/wcu
(`list.go`, `approval.go`). Change both or neither: both tests read
integrations/desktop-client/update/internal/wcu/testdata/approvals.json. Written with AI assistance (Claude).
"""
import base64
import datetime
import hashlib
import json
import re

from erpnext_drive_integrations.custom_hr import presence_rules

HEAD = 'wc-update-v2'
CALL = 'erpnext_drive_integrations.custom_hr.api.admin_setting_set'
PAGE = 'desktop_updates'
RELEASE, PHONES = 'release', 'phones'
CHANNEL = 'stable'       # trial builds are approved with a throw-away key and never come here
DAYS = 60                # as in Go: an approval counts for so long
PHONES_MAX = 20
ENGINE = re.compile(r'(?:[0-9.]{1,20}/)?[0-9.]{1,24}')      # "45.8.2/156.0.8078.159": Electron's version, then Chromium's
RELEASE_MAX = 4096       # characters of a release file; a real one has about 500
SERIAL_AHEAD_S = 86400
VERSION = re.compile(r'(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){1,3}', re.ASCII)
PRODUCT = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9._-]{0,38}[A-Za-z0-9])')
SUM = re.compile(r'[0-9a-f]{64}')
LETTERS = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'


class RuleError(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def written(data):
    """The one form in which a list counts: no spaces, the fields in this order (as Go writes them)."""
    return json.dumps(data, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def code(sum_hex):
    """The first 80 bits of a SHA-256 as a person compares them: 7F3K-92QM-4T6P-XW2H."""
    number = int(sum_hex[:20], 16)
    text = ''.join(LETTERS[number >> shift & 31] for shift in range(75, -1, -5))
    return '-'.join(text[i:i + 4] for i in range(0, 16, 4))


def phone_code(spki):
    return code(digest(base64.b64decode(spki)))


def _time(moment):
    return moment.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def numbers(version):
    parts = [int(n) for n in version.split('.')]
    return tuple(parts + [0] * (4 - len(parts)))


# ---------- a build that is ready ----------

def read_release(text, product):
    """The release file of a finished build of this product, strictly read: it comes from a person's computer."""
    try:
        if not isinstance(text, str) or len(text) > RELEASE_MAX:
            raise ValueError
        data = json.loads(text, object_pairs_hook=_once)
        package = data['package']
        good = (type(data['v']) is int and data['v'] == 1 and set(data) == {'v', 'product', 'channel', 'version', 'engine', 'phones', 'package'}
                and set(package) == {'name', 'size', 'sha256'} and PRODUCT.fullmatch(data['product'])
                and VERSION.fullmatch(data['version']) and product.package.fullmatch(package['name'])
                and type(package['size']) is int and 0 < package['size'] <= product.size_max and SUM.fullmatch(package['sha256'])
                and SUM.fullmatch(data['phones']) and ENGINE.fullmatch(data['engine']))
    except (ValueError, KeyError, TypeError, RecursionError):
        good = False
    if not good:
        raise RuleError('This is not the release file of a finished build.', 'release_invalid')
    if data['channel'] != CHANNEL:
        raise RuleError('This is a trial build. It is not for the PCs in use.', 'release_trial')
    if not product.takes_name(data['product']):
        raise RuleError('This build is for another product.', 'product_invalid')
    return data


def _once(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError('a name twice')
    return found


# ---------- the lists ----------

def release_list(release, serial, now, too_old_after=None, paused=False, paused_below=None):
    data = {'v': 2, 'product': release['product'], 'channel': CHANNEL, 'serial': serial, 'version': release['version'],
            'issued': _time(now), 'expires': _time(now + datetime.timedelta(days=DAYS))}
    if too_old_after:
        data['too_old_after'] = datetime.date.fromisoformat(str(too_old_after)).isoformat()
    if paused:
        data['paused'] = True
    if paused_below:
        data['paused_below'] = paused_below
    data['package'] = {name: release['package'][name] for name in ('name', 'size', 'sha256')}
    return data


def shown_release(data):
    """What the phone shows and signs. All that the list can do to a PC is in it."""
    below, pause = data.get('paused_below'), 'none'
    if data.get('paused') and below:
        pause = f'every version, and later still every version older than {below}'
    elif data.get('paused'):
        pause = 'every version'
    elif below:
        pause = f'every version older than {below}'
    lines = [f'{data["product"]} {data["version"]}', f'Code {code(data["package"]["sha256"])}',
             f'Channel {data["channel"]}', f'Pause: {pause}']
    if data.get('too_old_after'):
        lines.append(f'Older versions stop after {data["too_old_after"]}')
    return '\n'.join([*lines, f'List {digest(written(data))}'])


def phones_list(product, serial, keys, before=None):
    """The phones whose approval counts. `before`: the list it follows; none for the first one, which lies in the
    package's config.json."""
    keys = sorted({plain_key(key) for key in keys})
    if not PRODUCT.fullmatch(product or ''):
        raise RuleError('A product name is needed, as in config.json.', 'product_invalid')
    if not 0 < len(keys) <= PHONES_MAX:
        raise RuleError(f'1 to {PHONES_MAX} phones can approve updates.', 'phones_invalid')
    data = {'v': 1, 'product': product, 'channel': CHANNEL, 'serial': serial}
    if before:
        data['prev'] = digest(written(before))
    return dict(data, phones=keys)


def product_name(shown):
    """A product name made of the shown one ("ERP Desktop": ERPDesktop), for a deployment that has none yet; None when nothing is left."""
    name = re.sub(r'[^A-Za-z0-9._-]+', '', str(shown or ''))[:40].strip('._-')
    return name if PRODUCT.fullmatch(name) else None


def plain_key(spki):
    """A phone's public key in its one spelling, as the PCs want it; also from the sign-in service's form (a dict)."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    try:
        key = presence_rules._public_key(spki if isinstance(spki, dict) else {'spki': spki})
    except presence_rules.RuleError:
        raise RuleError('A phone key could not be read.', 'phones_invalid')
    return base64.b64encode(key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).decode()


def shown_phones(data):
    return '\n'.join([f'Phones that approve updates of {data["product"]}', f'Channel {data["channel"]}',
                      *(f'Phone {phone_code(key)}' for key in data['phones']), f'List {digest(written(data))}'])


def lowest_good(last, version, paused, false_alarm=False, told=None):
    """`paused_below` of a new list: the last one's lives on, and a version that ends a pause raises it, because those
    before it are not good. Only a false alarm frees the paused version itself. `told`: another one, by hand, for example
    when a flaw is found late, or `none`; the phone shows it."""
    last = last or {}
    lowest, was = last.get('paused_below'), last.get('version')
    if false_alarm and (not last.get('paused') or paused or version != was):
        raise RuleError('Only the paused version itself can be a false alarm.', 'pause_invalid')
    if false_alarm and told:    # it frees this one version; the older ones that were paused for a flaw stay so
        raise RuleError('A false alarm does not change which older versions are paused.', 'pause_invalid')
    if last.get('paused'):
        if numbers(version) < numbers(was):
            raise RuleError(f'Version {was} is paused. An older one cannot end that.', 'pause_invalid')
        if numbers(version) == numbers(was) and not paused and not false_alarm:
            raise RuleError(f'Version {was} is paused. A newer one ends that, or a false alarm.', 'pause_invalid')
        if numbers(version) > numbers(was) and (not lowest or numbers(version) > numbers(lowest)):
            lowest = version
    if told:
        if told != 'none' and not VERSION.fullmatch(str(told)):
            raise RuleError('A version like 1.2.3 is needed, or none.', 'pause_invalid')
        lowest = None if told == 'none' else told
    if lowest and numbers(version) < numbers(lowest):
        raise RuleError(f'Versions older than {lowest} are paused.', 'pause_invalid')
    return lowest


# ---------- the phone's approval ----------

def check(signed, signature, body, keys, key, shown):
    """The key (its SPKI) of the trusted phone that approved exactly this text with this very request, or a refusal. The
    PCs check the same again; this keeps the ERP from publishing what they would refuse."""
    try:
        raw, _document = presence_rules.signed_document(signed)
        by = next((spki for spki in keys if presence_rules.verify_signature({'spki': spki}, presence_rules.DECISION, raw,
                                                                            signature)), None)
    except presence_rules.RuleError:
        by = None
    if by is None:
        raise RuleError('This phone does not count for updates.', 'phone_not_trusted')
    try:
        document = json.loads(raw.decode('utf-8'), object_pairs_hook=_once)
        sent = json.loads(body.decode('utf-8'), object_pairs_hook=_once)
        at = datetime.datetime.fromisoformat(document['signed_at'].replace('Z', '+00:00'))
        good = (document['method'] == CALL and document['body_sha256'] == digest(body) and sent['page'] == PAGE
                and sent['key'] == key and sent['value'] == shown and sent['computer_request']
                and sent['request_id'] and sent['request_id'] == document['request_id'] and at.tzinfo is not None)
    except (ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise RuleError('The phone approved something else.', 'approval_other')
    return by


def approval(signed, signature, body):
    return {'body': base64.b64encode(body).decode(), 'signed': signed.rstrip('='), 'signature': signature.rstrip('=')}


def publish(list_bytes, approved, chain):
    """The file the PCs read. `chain`: (list bytes, approval) of every later list of phones, oldest first."""
    steps = [{'list': base64.b64encode(data).decode(), 'approval': each} for data, each in chain]
    return b'\n'.join([HEAD.encode(), written({'chain': steps, 'approval': approved}), list_bytes])
