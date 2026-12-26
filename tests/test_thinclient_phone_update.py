"""The thin client's check of an update approved on an administrator's phone (owner, 25 December 2026: "7= go, for TC
too"): tcphoneupdate.py, the second reader of the update list v2 (integrations/desktop-client/CONTRACT.md section 11).

  - The shared examples: fixtures/tc_phone_update/list-v2.json is a copy of the Windows client's
    update/internal/wcu/testdata/list-v2.json at commit 82adc9185 (78 cases, throw-away keys, made by
    tests/desktop_update_vectors.py on that branch). Every case must read as it does for their Go reader: the same code
    and the same list of phones kept. A new copy of their file replaces ours; nothing else changes.
  - The thin client's own rules with real P-256 signatures, keys made in the test (the cryptography package, as the
    phone's key would sign): replays, an old list, an unapproved phone, a phone added by an approved phone, 60 days.
  - The switch (off unless the image carries update-approval.json) and the stick's update step.
Written with AI assistance (Claude)."""
import base64
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True   # nothing compiled may land in the folder that is copied into the image
ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'integrations' / 'thinclient' / 'rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
import tcphoneupdate as t  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_thinclient_stick import load  # noqa: E402

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
except ImportError:   # CI installs it (PyJWT[crypto]); without it only the shared examples run
    ec = None

EXAMPLES = Path(__file__).resolve().parent / 'fixtures' / 'tc_phone_update' / 'list-v2.json'
EXAMPLES_COMMIT = '82adc9185'
CODES = ('ok', 'list_too_large', 'list_damaged', 'list_product', 'list_channel', 'list_invalid', 'list_expired',
         'list_not_yet', 'list_serial', 'approval_unknown', 'approval_other', 'approval_damaged', 'approval_clock',
         'chain_broken')
DAY = datetime.datetime(2027, 1, 10, 12, 0, 0, tzinfo=datetime.timezone.utc)


def stamp(when):
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


def b64(data):
    return base64.b64encode(data).decode('ascii')


def url64(data):
    return base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')


class SharedExamples(unittest.TestCase):
    """The 78 examples of CONTRACT.md section 11 read as the Windows client's Go reader reads them."""

    def test_every_example_reads_as_for_the_go_reader(self):
        data = json.loads(EXAMPLES.read_text(encoding='utf-8'))
        seen = set()
        for i, case in enumerate(data['cases']):
            with self.subTest(case=i, name=case['name']):
                # The Windows client's package rules: the examples are made for its product ("stand-in").
                rules = t.Rules(case['product'], case['channel'], ending=r'\.zip', package_max=1 << 30, pause=True,
                                package_only=None)
                known = t._typed(case['known_phones'], t.SPECS['phones'])
                file = bytes(case['zero_bytes']) if case.get('zero_bytes') else base64.b64decode(case['file'])
                try:
                    _, phones, _ = t.read_list(file, rules, known, t.parse_time(case['now']), case['last_serial'])
                    got = 'ok'
                except t.Refused as exc:
                    got, phones = exc.code, exc.phones
                self.assertEqual(got, case['want'])
                self.assertEqual(t.phones_sum(phones), case['phones_after'], 'another list of phones is kept')
                seen.add(case['want'])
        self.assertEqual(len(data['cases']), 78)
        self.assertEqual(seen, set(CODES))

    def test_the_good_examples_are_refused_by_the_thin_clients_rules(self):
        """The thin client takes product "thinclient" only, whatever else a list holds."""
        data = json.loads(EXAMPLES.read_text(encoding='utf-8'))
        for case in data['cases']:
            if case['want'] != 'ok':
                continue
            known = t._typed(case['known_phones'], t.SPECS['phones'])
            with self.assertRaises(t.Refused) as caught:
                t.read_list(base64.b64decode(case['file']), t.tc_rules(), known, t.parse_time(case['now']))
            self.assertIn(caught.exception.code, ('list_product', 'chain_broken'), case['name'])

    def test_the_short_code_is_the_contracts(self):
        self.assertEqual(t.short_code('0' * 64), '0000-0000-0000-0000')
        self.assertEqual(t.short_code('f' * 64), 'ZZZZ-ZZZZ-ZZZZ-ZZZZ')
        self.assertEqual(t.short_code('7692c3ad3540bb803c020b3aee66cd8887123234ea0c6e7143c0add73ff431ed'),
                         'ET9C-7B9N-82XR-0F02')
        self.assertEqual(t.short_code('0123456789abcdef' * 4), '04HM-ASW9-NF6Y-Y093')
        self.assertEqual(t.short_code('short'), '')


class Phone:
    """A phone of the phone app: its P-256 key signs "unformat-decision-v1\\n" and the document over the request."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        der = self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                 serialization.PublicFormat.SubjectPublicKeyInfo)
        self.public = b64(der)

    def approve(self, key, shown, signed_at=DAY, raw=False, body=None, document=None):
        sent = {'before': '', 'computer_request': 'AAAAAAAAAAAAAAAAAAAAAA', 'key': key, 'page': 'desktop_updates',
                'reason': 'a test', 'request_id': 'r-1', 'value': shown}
        sent.update(body or {})
        body_bytes = json.dumps(sent).encode('utf-8')
        doc = {'user': 'admin@example.com', 'method': t.APPROVAL_CALL, 'request_id': 'r-1',
               'body_sha256': hashlib.sha256(body_bytes).hexdigest(), 'signed_at': stamp(signed_at),
               'clock_offset_s': 0}
        doc.update(document or {})
        doc_bytes = json.dumps(doc).encode('utf-8')
        sig = self.key.sign(t.DECISION_HEAD + doc_bytes, ec.ECDSA(hashes.SHA256()))
        if raw:
            r, s = decode_dss_signature(sig)
            sig = r.to_bytes(32, 'big') + s.to_bytes(32, 'big')
        return {'body': b64(body_bytes), 'signed': url64(doc_bytes), 'signature': url64(sig)}


def phones_list(serial, *phones, prev=None, product=t.PRODUCT, channel='stable'):
    out = {'v': 1, 'product': product, 'channel': channel, 'serial': serial, 'prev': prev or '',
           'phones': sorted((p.public for p in phones), key=lambda k: k.encode())}
    return t._typed(out, t.SPECS['phones'])


def link(new, by):
    return {'list': b64(t.written(new, 'phones')), 'approval': by.approve(t.KEY_PHONES, t.shown_phones(new))}


def manifest(short='v1.14', version='20270110-abc1234'):
    files = {name: {'size': 1, 'sha256': '0' * 64} for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs')}
    return json.dumps({'version': version, 'short': short, 'files': files}, sort_keys=True).encode('utf-8')


def tc_list(man, version='1.14', serial=None, **extra):
    value = {'v': 2, 'product': t.PRODUCT, 'channel': 'stable', 'serial': serial or int(DAY.timestamp()),
             'version': version, 'issued': stamp(DAY), 'expires': stamp(DAY + datetime.timedelta(days=60)),
             'package': {'name': 'latest.json', 'size': len(man), 'sha256': hashlib.sha256(man).hexdigest()}}
    value.update(extra)
    return t._typed(value, t.SPECS['list'])


def publish(lst, approval, chain=()):
    envelope = {'chain': list(chain), 'approval': approval}
    return b'\n'.join([t.LIST_HEAD, t.written(envelope, 'envelope'), t.written(lst, 'list')])


@unittest.skipIf(ec is None, 'needs the cryptography package')
class ThinClient(unittest.TestCase):
    def setUp(self):
        self.owner, self.admin, self.stranger = Phone(), Phone(), Phone()
        self.first = phones_list(int(DAY.timestamp()) - 7200, self.owner)   # built into the image
        self.man = manifest()
        self.lst = tc_list(self.man)

    def read(self, file, now=DAY, last_serial=0, man=None):
        try:
            lst, phones, _ = t.check_tc_update(file, man or self.man, self.first, now, last_serial)
            return 'ok', phones
        except t.Refused as exc:
            return exc.code, exc.phones

    def approved(self, by=None, lst=None, **kw):
        lst = lst or self.lst
        return (by or self.owner).approve(t.KEY_RELEASE, t.shown_release(lst), **kw)

    def test_the_owners_phone_counts_from_the_start(self):
        for raw in (False, True):   # DER as Android gives it, or r and s side by side
            self.assertEqual(self.read(publish(self.lst, self.approved(raw=raw)))[0], 'ok')

    def test_the_phone_shows_the_thin_client_its_code_and_the_list(self):
        text = t.shown_release(self.lst).split('\n')
        self.assertEqual(text[0], 'thinclient 1.14')
        self.assertEqual(text[1], 'Code ' + t.short_code(hashlib.sha256(self.man).hexdigest()))
        self.assertEqual(text[2:4], ['Channel stable', 'Pause: none'])
        self.assertEqual(text[4], 'List ' + hashlib.sha256(t.written(self.lst, 'list')).hexdigest())

    def test_a_phone_nobody_approved_does_not_count(self):
        self.assertEqual(self.read(publish(self.lst, self.approved(self.stranger)))[0], 'approval_unknown')

    def test_a_phone_cannot_let_itself_in(self):
        mine = phones_list(int(DAY.timestamp()) - 3600, self.owner, self.stranger, prev=t.phones_sum(self.first))
        code, phones = self.read(publish(self.lst, self.approved(self.stranger), [link(mine, self.stranger)]))
        self.assertEqual(code, 'approval_unknown')
        self.assertEqual(phones, self.first)

    def test_a_phone_added_by_a_phone_that_counts_then_counts(self):
        both = phones_list(int(DAY.timestamp()) - 3600, self.owner, self.admin, prev=t.phones_sum(self.first))
        code, phones = self.read(publish(self.lst, self.approved(self.admin), [link(both, self.owner)]))
        self.assertEqual((code, phones), ('ok', both))
        self.assertEqual(self.read(publish(self.lst, self.approved(self.admin)))[0], 'approval_unknown')   # no link

    def test_a_removed_phone_stays_removed_on_a_pc_that_read_the_removal(self):
        both = phones_list(int(DAY.timestamp()) - 3600, self.owner, self.admin, prev=t.phones_sum(self.first))
        alone = phones_list(int(DAY.timestamp()) - 1800, self.owner, prev=t.phones_sum(both))
        chain = [link(both, self.owner), link(alone, self.owner)]
        code, phones = self.read(publish(self.lst, self.approved(self.admin), chain))
        self.assertEqual((code, phones), ('approval_unknown', alone))   # the newer phones are kept all the same
        # A PC that knows the removal is not taken back by a file that brings the old chain only.
        lst, phones, _ = t.read_list(publish(self.lst, self.approved(), chain[:1]), t.tc_rules(), alone, DAY)
        self.assertEqual(phones, alone)
        with self.assertRaises(t.Refused) as caught:
            t.read_list(publish(self.lst, self.approved(self.admin), chain[:1]), t.tc_rules(), alone, DAY)
        self.assertEqual((caught.exception.code, caught.exception.phones), ('approval_unknown', alone))

    def test_a_replayed_older_list_is_refused_the_same_again_is_taken(self):
        file = publish(self.lst, self.approved())
        self.assertEqual(self.read(file, last_serial=self.lst['serial'] + 1)[0], 'list_serial')
        self.assertEqual(self.read(file, last_serial=self.lst['serial'])[0], 'ok')

    def test_an_approval_does_not_carry_over_to_another_list(self):
        other = tc_list(self.man, serial=self.lst['serial'] - 60)
        self.assertEqual(self.read(publish(other, self.approved()))[0], 'approval_other')
        # The approval of a list of phones, or of the Windows client's list, is no approval of an update.
        as_phones = self.owner.approve(t.KEY_PHONES, t.shown_release(self.lst))
        self.assertEqual(self.read(publish(self.lst, as_phones))[0], 'approval_other')
        windows = dict(self.lst, product='stand-in')
        self.assertEqual(self.read(publish(self.lst, self.approved(lst=windows)))[0], 'approval_other')

    def test_an_approval_counts_for_60_days(self):
        file = publish(self.lst, self.approved())
        self.assertEqual(self.read(file, now=DAY + datetime.timedelta(days=60))[0], 'ok')
        self.assertEqual(self.read(file, now=DAY + datetime.timedelta(days=60, seconds=1))[0], 'list_expired')

    def test_an_old_list_with_a_long_expiry_still_runs_out_after_60_days(self):
        lst = tc_list(self.man, expires=stamp(DAY + datetime.timedelta(days=365)))
        file = publish(lst, self.approved(lst=lst))
        self.assertEqual(self.read(file, now=DAY + datetime.timedelta(days=61))[0], 'list_expired')

    def test_a_list_from_the_future_is_refused(self):
        file = publish(self.lst, self.approved(signed_at=DAY + datetime.timedelta(hours=25)))
        self.assertEqual(self.read(file)[0], 'list_not_yet')

    def test_another_product_or_channel_is_refused(self):
        for change, code in (({'product': 'stand-in'}, 'list_product'), ({'channel': 'trial'}, 'list_channel')):
            lst = dict(self.lst, **change)
            self.assertEqual(self.read(publish(lst, self.approved(lst=lst)))[0], code)

    def test_pause_and_last_day_are_refused_the_thin_client_cannot_carry_them_out(self):
        for change in ({'paused': True}, {'paused_below': '1.13'}, {'too_old_after': '2027-01-31'}):
            lst = dict(self.lst, **change)
            self.assertEqual(self.read(publish(lst, self.approved(lst=lst)))[0], 'list_invalid', change)

    def test_only_latest_json_is_the_package(self):
        for name in ('wc-1.14.zip', 'other.json'):
            lst = dict(self.lst, package=dict(self.lst['package'], name=name))
            self.assertEqual(self.read(publish(lst, self.approved(lst=lst)))[0], 'list_invalid', name)

    def test_the_approval_names_this_very_list_of_files(self):
        file = publish(self.lst, self.approved())
        self.assertEqual(self.read(file, man=self.man.replace(b'abc1234', b'abc1235'))[0], 'package_other')
        lst = tc_list(manifest('v1.15'), version='1.15')
        self.assertEqual(self.read(publish(lst, self.approved(lst=lst)), man=manifest('v1.15'))[0], 'ok')
        wrong = tc_list(manifest('v1.15'), version='1.16')
        self.assertEqual(self.read(publish(wrong, self.approved(lst=wrong)), man=manifest('v1.15'))[0],
                         'package_other')
        test = tc_list(manifest('v1.15 test'), version='1.15')
        self.assertEqual(self.read(publish(test, self.approved(lst=test)), man=manifest('v1.15 test'))[0],
                         'package_other')   # a test build's list is for the trial channel only


@unittest.skipIf(ec is None, 'needs the cryptography package')
class Signatures(unittest.TestCase):
    """The written-out ECDSA P-256 check against the cryptography package's signatures."""

    def test_it_accepts_their_signatures_and_refuses_changed_ones(self):
        phone = Phone()
        point = t.phone_key(phone.public)
        self.assertIsNotNone(point)
        for n in range(12):
            message = os.urandom(10 + n * 7)
            sig = phone.key.sign(message, ec.ECDSA(hashes.SHA256()))
            self.assertTrue(t.signed_by(point, message, sig))
            self.assertFalse(t.signed_by(point, message + b'x', sig))
            self.assertFalse(t.signed_by(t.phone_key(Phone().public), message, sig))
            r, s = decode_dss_signature(sig)
            self.assertTrue(t.signed_by(point, message, r.to_bytes(32, 'big') + s.to_bytes(32, 'big')))
            self.assertFalse(t.signed_by(point, message, r.to_bytes(32, 'big') + (s ^ 1).to_bytes(32, 'big')))

    def test_one_key_one_spelling(self):
        key = Phone().key.public_key()
        compressed = key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.CompressedPoint)
        spki = base64.b64decode(Phone().public)
        self.assertIsNone(t.phone_key(b64(spki[:-65] + compressed + bytes(32))))
        self.assertIsNone(t.phone_key(b64(spki[:-1] + bytes([spki[-1] ^ 1]))))   # not on the curve
        self.assertIsNone(t.phone_key(b64(spki)[:-2] + '\n' + b64(spki)[-2:]))
        self.assertIsNone(t.phone_key(b64(spki) + '='))


@unittest.skipIf(ec is None, 'needs the cryptography package')
class Switch(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.owner, self.admin = Phone(), Phone()
        self.first = phones_list(int(DAY.timestamp()) - 7200, self.owner)
        self.conf = self.root / 'update-approval.json'
        self.kept = self.root / 'data' / 'update-phones.json'
        self.man = manifest()
        self.lst = tc_list(self.man)
        self.fetched = []

    def turn_on(self, mode='key-and-phone', phones=None):
        self.conf.write_text(json.dumps({'mode': mode, 'channel': 'stable',
                                         'trusted_phones': phones or self.first}, indent=2), encoding='utf-8')

    def gate(self, file):
        def fetch(url):
            self.fetched.append(url)
            if file is None:
                raise OSError('404')
            return file
        return t.stick_gate('https://updates.example.com/tc/', self.man, fetch, DAY, str(self.conf), str(self.kept))

    def test_off_when_the_image_has_no_file_and_nothing_is_fetched(self):
        self.assertIsNone(self.gate(None))
        self.assertEqual(self.fetched, [])
        self.turn_on('off')
        self.assertIsNone(self.gate(None))
        self.assertEqual(self.fetched, [])

    def test_on_it_fetches_the_list_beside_latest_json_and_needs_an_approval(self):
        self.turn_on()
        self.assertEqual(self.gate(None), 'list_missing')
        self.assertEqual(self.fetched, ['https://updates.example.com/tc/latest.list'])
        good = publish(self.lst, self.owner.approve(t.KEY_RELEASE, t.shown_release(self.lst)))
        self.assertIsNone(self.gate(good))
        self.assertEqual(json.loads(self.kept.read_text(encoding='utf-8'))['serial'], self.lst['serial'])
        older = tc_list(self.man, serial=self.lst['serial'] - 1)
        self.assertEqual(self.gate(publish(older, self.owner.approve(t.KEY_RELEASE, t.shown_release(older)))),
                         'list_serial')

    def test_a_mode_without_the_key_or_a_damaged_file_refuses(self):
        for text in ('{"mode": "phone"}', 'not json', '{"mode": "key-and-phone"}'):
            self.conf.write_text(text, encoding='utf-8')
            self.assertIn(self.gate(b'x'), ('config_damaged', 'config_phones'), text)

    def test_the_newer_phones_are_kept_and_cannot_be_added_to_by_hand(self):
        self.turn_on()
        both = phones_list(int(DAY.timestamp()) - 3600, self.owner, self.admin, prev=t.phones_sum(self.first))
        chain = [link(both, self.owner)]
        refused = tc_list(self.man, paused=True)   # refused, but the chain before it is kept
        self.assertEqual(self.gate(publish(refused, self.owner.approve(t.KEY_RELEASE, t.shown_release(refused)),
                                           chain)), 'list_invalid')
        by_admin = publish(self.lst, self.admin.approve(t.KEY_RELEASE, t.shown_release(self.lst)))
        self.assertIsNone(self.gate(by_admin))   # the admin's phone counts from the kept chain
        # Someone writes the PC's data: a list of phones nobody approved is dropped, not taken.
        stranger = Phone()
        mine = phones_list(int(DAY.timestamp()), self.owner, stranger, prev=t.phones_sum(both))
        kept = json.loads(self.kept.read_text(encoding='utf-8'))
        kept['chain'].append({'list': b64(t.written(mine, 'phones')), 'approval': kept['chain'][0]['approval']})
        self.kept.write_text(json.dumps(kept), encoding='utf-8')
        by_stranger = publish(self.lst, stranger.approve(t.KEY_RELEASE, t.shown_release(self.lst)))
        self.assertEqual(self.gate(by_stranger), 'approval_unknown')


@unittest.skipIf(ec is None, 'needs the cryptography package')
class StickUpdate(unittest.TestCase):
    """thinclient-stick update: the phone check runs after the key's check, and only when the image turns it on."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live toram tc_slot=A quiet\n', encoding='utf-8')
        self.mod = load(str(cmd))
        self.site = {'latest.json': manifest(), 'latest.json.sig': b'sig'}

    def run_update(self, conf_path):
        class PastTheChecks(Exception):
            pass

        def fetch(url, kbps):
            name = url.rsplit('/', 1)[1]
            if name not in self.site:
                raise OSError('404')
            yield self.site[name]

        def mounted(*a, **k):
            raise PastTheChecks
        with mock.patch.object(self.mod, 'fetch', fetch), mock.patch.object(self.mod, 'verify_manifest',
                                                                            return_value=True), \
                mock.patch.object(self.mod, 'mounted', mounted), \
                mock.patch.object(t, 'APPROVAL_CONF', str(conf_path)), \
                mock.patch.object(t, 'PHONES_KEPT', str(self.root / 'kept.json')):
            try:
                return self.mod.update({'update_url': 'https://updates.example.com/tc', 'update_max_kbps': 0})
            except PastTheChecks:
                return 'went on'

    def test_switch_off_the_update_goes_on_as_today(self):
        self.assertEqual(self.run_update(self.root / 'none.json'), 'went on')

    def test_switch_on_without_an_approval_the_update_is_refused(self):
        conf = self.root / 'update-approval.json'
        conf.write_text(json.dumps({'mode': 'key-and-phone', 'trusted_phones': phones_list(1, Phone())}),
                        encoding='utf-8')
        self.assertEqual(self.run_update(conf), 3)


if __name__ == '__main__':
    unittest.main()
