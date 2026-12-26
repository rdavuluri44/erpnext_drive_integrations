"""The lists of the Windows client's updates and the phone's approval (P198), without Frappe. The file
integrations/desktop-client/update/internal/wcu/testdata/approvals.json is written here (`python tests/test_desktop_updates.py
--write`, with keys that are thrown away) and read by Go's tests too, so that both sides stay alike."""
import base64
import datetime
import json
import sys
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from erpnext_drive_integrations.desktop_updates import products, rules  # noqa: E402

VECTORS = ROOT / 'integrations/desktop-client/update/internal/wcu/testdata/approvals.json'
NOW = datetime.datetime(2027, 1, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)
SERIAL = int(NOW.timestamp())
BUILD = {'v': 1, 'product': 'stand-in', 'channel': 'stable', 'version': '1.2.0', 'engine': '45.8.2/156.0.8078.159',
         'phones': '0' * 64, 'package': {'name': 'wc-1.2.0.zip', 'size': 1000, 'sha256': 'ab' * 32}}


class Phone:
    """As the phone app signs: SignedDecision.kt and its request."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.spki = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

    def send(self, key, value, at=NOW, pair=False, document=None, **more):
        body = json.dumps(dict({'before': '', 'computer_request': 'A' * 22, 'key': key, 'page': rules.PAGE,
                                'reason': 'Größer, better', 'request_id': 'r-1', 'value': value}, **more),
                          sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
        said = dict({'user': 'admin@example.com', 'method': rules.CALL, 'request_id': 'r-1',
                     'body_sha256': rules.digest(body), 'signed_at': at.astimezone(datetime.timezone(
                         datetime.timedelta(hours=5, minutes=30))).isoformat(), 'clock_offset_s': 2}, **(document or {}))
        raw = json.dumps(said, separators=(',', ':')).encode()
        made = self.key.sign(b'unformat-decision-v1\n' + raw, ec.ECDSA(hashes.SHA256()))
        if pair:
            made = b''.join(n.to_bytes(32, 'big') for n in utils.decode_dss_signature(made))
        return _b64(raw), _b64(made), body


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def write():
    first, second = Phone(), Phone()
    config = rules.phones_list('stand-in', SERIAL - 7200, [first.spki])
    phones = rules.phones_list('stand-in', SERIAL - 3600, [first.spki, second.spki], config)
    step = first.send(rules.PHONES, rules.shown_phones(phones), NOW - datetime.timedelta(hours=1))
    data = rules.release_list(BUILD, SERIAL, NOW, '2027-01-31', paused_below='1.1.0')
    sent = second.send(rules.RELEASE, rules.shown_release(data), pair=True)
    out = {
        'config': {'product': 'stand-in', 'name': 'Stand-in', 'publisher': 'Example',
                   'update_url': 'https://updates.example.com/updates.list', 'trusted_phones': config},
        'now': '2027-01-10T12:00:00Z',
        'file': rules.publish(rules.written(data), rules.approval(*sent),
                              [(rules.written(phones), rules.approval(*step))]).decode(),
        'release': rules.shown_release(data), 'phones': rules.shown_phones(phones),
        'codes': {s: rules.code(s) for s in ('00' * 32, 'ff' * 32, rules.digest(b'one'), '0123456789abcdef' * 4)}}
    VECTORS.parent.mkdir(exist_ok=True)
    VECTORS.write_text(json.dumps(out, indent=1) + '\n', 'utf-8', newline='\n')


def refused(call, *args, **more):
    try:
        call(*args, **more)
    except rules.RuleError as error:
        return error.code
    return None


class Lists(unittest.TestCase):
    def test_the_same_as_go(self):
        kept = json.loads(VECTORS.read_text('utf-8'))
        head, line, text = kept['file'].split('\n')
        envelope, data = json.loads(line), json.loads(text)
        self.assertEqual((head, rules.shown_release(data)), ('wc-update-v2', kept['release']))
        self.assertEqual(rules.written(data).decode(), text)
        phones = json.loads(base64.b64decode(envelope['chain'][0]['list']))
        self.assertEqual(rules.shown_phones(phones), kept['phones'])
        said = envelope['approval']
        self.assertIn(rules.check(said['signed'], said['signature'], base64.b64decode(said['body']), phones['phones'],
                                  rules.RELEASE, kept['release']), phones['phones'])
        for sum_hex, code in kept['codes'].items():
            self.assertEqual(rules.code(sum_hex), code)

    def test_a_release_file(self):
        good = json.dumps(BUILD)
        self.assertEqual(rules.read_release(good, products.WINDOWS), BUILD)
        bad = 'release_invalid'
        for change, code in (({'channel': 'trial'}, 'release_trial'), ({'version': '1.2'}, None), ({'version': 'x'}, bad),
                             ({'v': 2}, bad), ({'more': 1}, bad), ({'phones': ''}, bad), ({'version': '1.\u0663'}, bad),
                             ({'package': []}, bad), ({'package': dict(BUILD['package'], size=True)}, bad),
                             ({'package': dict(BUILD['package'], name='../wc.zip')}, bad)):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(BUILD, **change)), products.WINDOWS), code, change)
        for change in ({'v': True}, {'v': 1.0}, {'engine': '1' * 41}, {'engine': 5}, {'engine': 'unknown'}, {'engine': '1/2/3'}, {'engine': '45.8.2/'}, {'engine': '45.8.2\n'}, {'version': ['1.2']}, {'product': None}, {'package': 'x'},
                       {'package': dict(BUILD['package'], size=1.5)}, {'package': dict(BUILD['package'], sha256='AB' * 32)}):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(BUILD, **change)), products.WINDOWS), bad, change)
        # from a person's computer: anything may come, of any size and depth
        self.assertEqual(rules.read_release(good + ' ' * (rules.RELEASE_MAX - len(good)), products.WINDOWS), BUILD)
        for text in (None, 5, BUILD, good.encode(), good + ' ' * rules.RELEASE_MAX, '[' * 4000, '{"a":' * 700, '9' * 4090, '\x00', 'MZ\x90'):
            self.assertEqual(refused(rules.read_release, text, products.WINDOWS), bad, str(text)[:9])
        for text in ('', '[]', 'null', good + 'x', '{"v":1,' + good[1:]):
            self.assertEqual(refused(rules.read_release, text, products.WINDOWS), bad, text[:9])

    def test_the_pause_lives_on(self):
        def last(version, below=None, paused=False):
            return {'version': version, 'paused_below': below, 'paused': paused}
        no = 'pause_invalid'
        for what, before, version, paused, alarm, want, *told in (
                ('the first list', None, '1.0', False, False, None),
                ('nothing was ever paused', last('1.0'), '1.1', False, False, None),
                ('the fix', last('1.0', None, True), '1.1', False, False, '1.1'),
                ('the version after the fix', last('1.1', '1.1'), '1.2', False, False, '1.1'),
                ('the fix again, for its date', last('1.1', '1.1'), '1.1', False, False, '1.1'),
                ('a second pause', last('1.2', '1.1', True), '1.3', False, False, '1.3'),
                ('a new version that stays paused', last('1.0', None, True), '1.1', True, False, '1.1'),
                ('a false alarm', last('1.2', '1.1', True), '1.2', False, True, '1.1'),
                ('the paused version, without a word', last('1.0', None, True), '1.0', False, False, no),
                ('the pause again', last('1.0', None, True), '1.0', True, False, None),
                ('an older version in a pause', last('1.1', None, True), '1.0', False, False, no),
                ('a false alarm that frees older ones', last('1.2', '1.1', True), '1.2', False, True, no, 'none'),
                ('a false alarm that is a pause', last('1.2', '1.1', True), '1.2', True, True, no),
                ('a false alarm without a pause', last('1.0'), '1.0', False, True, no),
                ('a false alarm with another version', last('1.0', None, True), '1.1', False, True, no),
                ('a paused version', last('1.2', '1.1'), '1.0', False, False, no),
                ('by number, not by letter', last('1.9', '1.9'), '1.10', False, False, '1.9'),
                ('raised by hand', last('1.2'), '1.2', False, False, '1.1', '1.1'),
                ('taken away by hand', last('1.2', '1.2'), '1.2', False, False, None, 'none'),
                ('above the version itself', last('1.2'), '1.2', False, False, no, '1.3'),
                ('no version', last('1.2'), '1.2', False, False, no, 'all')):
            try:
                got = rules.lowest_good(before, version, paused, alarm, *told)
            except rules.RuleError as error:
                got = error.code
            self.assertEqual(got, want, what)

    def test_phones(self):
        one, two = Phone(), Phone()
        self.assertEqual(rules.phones_list('stand-in', 1, [two.spki, one.spki, one.spki])['phones'], sorted([one.spki, two.spki]))
        self.assertEqual(refused(rules.phones_list, 'stand-in', 1, []), 'phones_invalid')
        self.assertEqual(refused(rules.phones_list, 'stand-in', 1, ['AAAA']), 'phones_invalid')
        self.assertEqual(refused(rules.phones_list, 'a b', 1, [one.spki]), 'product_invalid')


class Products(unittest.TestCase):
    def test_every_product_has_every_fact(self):
        for key, product in products.ALL.items():
            self.assertEqual(product.key, key)
            self.assertTrue(product.package and product.size_max and product.place, key)
            self.assertLessEqual(product.fields, {'too_old_after', 'paused', 'paused_below'})
        self.assertEqual([product.label for product in products.ALL.values()], ['Updates of the Windows client', 'Updates of the thin client'],
                         'the headings on the phone (owner, 26 December 2026)')
        self.assertEqual((products.THIN_CLIENT.name, products.THIN_CLIENT.takes_name('thinclient')), ('thinclient', True))
        for name in ('thinclient', 'ThinClient', None, 5):
            self.assertFalse(products.WINDOWS.takes_name(name), name)

    def test_a_release_file_of_the_thin_client(self):
        thin, package = products.THIN_CLIENT, {'name': 'latest.json', 'size': 65536, 'sha256': 'ab' * 32}
        data = dict(BUILD, product='thinclient', version='1.15', package=package)
        self.assertEqual(rules.read_release(json.dumps(data), thin), data)
        for change in ({'size': 65537}, {'name': 'latest.json.sig'}, {'name': 'xlatest.json'}, {'name': 'wc-1.15.zip'}):
            self.assertEqual(refused(rules.read_release, json.dumps(dict(data, package=dict(package, **change))), thin), 'release_invalid')
        self.assertEqual(refused(rules.read_release, json.dumps(dict(data, version='v1.15')), thin), 'release_invalid')
        self.assertEqual(refused(rules.read_release, json.dumps(dict(data, channel='trial')), thin), 'release_trial')
        self.assertFalse(thin.on, 'the owner decides when')

    def test_the_records_know_the_products(self):
        for name in ('desktop_release', 'desktop_update_list'):
            data = json.loads((ROOT / f'erpnext_drive_integrations/cloud_integrations/doctype/{name}/{name}.json').read_text('utf-8'))
            field, = [f for f in data['fields'] if f['fieldname'] == 'product']
            self.assertEqual(field['options'].split('\n'), list(products.ALL))


class Approvals(unittest.TestCase):
    def test_only_what_the_phone_showed(self):
        phone, other = Phone(), Phone()
        shown = rules.shown_release(rules.release_list(BUILD, SERIAL, NOW))

        def ask(sent, keys=(phone.spki,), key=rules.RELEASE, text=shown):
            return refused(rules.check, *sent, keys, key, text)
        good = phone.send(rules.RELEASE, shown)
        self.assertIsNone(ask(good))
        self.assertIsNone(ask(phone.send(rules.RELEASE, shown, pair=True)))
        self.assertEqual(ask(good, (other.spki,)), 'phone_not_trusted')
        self.assertEqual(ask(('', good[1], good[2])), 'phone_not_trusted')
        self.assertEqual(ask((good[0], 'AAAA', good[2])), 'phone_not_trusted')
        self.assertEqual(ask(good, key=rules.PHONES), 'approval_other')
        self.assertEqual(ask(good, text=shown + ' '), 'approval_other')
        self.assertEqual(ask((good[0], good[1], good[2] + b' ')), 'approval_other')
        self.assertEqual(ask(phone.send(rules.RELEASE, 5)), 'approval_other')
        for more in ({'page': 'app'}, {'computer_request': None}, {'request_id': 'r-2'},
                     {'document': {'method': 'x'}}, {'document': {'signed_at': '2027-01-10T12:00:00'}}):
            self.assertEqual(ask(phone.send(rules.RELEASE, shown, **more)), 'approval_other', more)


if __name__ == '__main__':
    if sys.argv[1:] == ['--write']:
        write()
    else:
        unittest.main()
