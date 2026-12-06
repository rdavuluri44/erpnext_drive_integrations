"""Phone hardware check (P135): Android key attestation verified on the server (custom_hr/attestation.py).

Offline. Synthetic chains are built here with `cryptography` under our own test root (patched in as GOOGLE_ROOTS),
with a hand-built KeyDescription, so every failure code is reached. A real chain from Google's sample library
(tests/attestation/google-sample-ec-tee-chain.txt, Apache-2.0) checks the pinned roots and the parser on real data."""
import hashlib
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.oid import NameOID

from erpnext_drive_integrations.custom_hr import attestation

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests' / 'attestation' / 'google-sample-ec-tee-chain.txt'   # PEM text; *.pem is git-ignored
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
PACKAGE = 'org.example.fieldapp'
SIGNER = hashlib.sha256(b'our release signing certificate').digest()
CHALLENGE = b'server-challenge-0123456789abcdef'


# ---- DER writer for the KeyDescription ----

def _len(n):
    if n < 0x80:
        return bytes([n])
    body = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(body)]) + body


def tlv(tag, content):
    return tag + _len(len(content)) + content


def seq(*items):
    return tlv(b'\x30', b''.join(items))


def set_of(*items):
    return tlv(b'\x31', b''.join(sorted(items)))


def integer(v, tag=b'\x02'):
    return tlv(tag, v.to_bytes(max(1, (v.bit_length() + 8) // 8), 'big', signed=True))


def enum(v):
    return integer(v, b'\x0a')


def octets(b):
    return tlv(b'\x04', b)


def boolean(v):
    return tlv(b'\x01', b'\xff' if v else b'\x00')


def explicit(number, inner):
    """[number] EXPLICIT, context class, constructed, high tag number form."""
    if number < 31:
        return tlv(bytes([0xA0 | number]), inner)
    groups = []
    while True:
        groups.insert(0, number & 0x7F)
        number >>= 7
        if not number:
            break
    tag = bytes([0xBF] + [g | 0x80 for g in groups[:-1]] + [groups[-1]])
    return tlv(tag, inner)


def application_id(packages=(PACKAGE,), digests=(SIGNER,)):
    infos = [seq(octets(p.encode()), integer(42)) for p in packages]
    return octets(seq(set_of(*infos), set_of(*[octets(d) for d in digests])))


def key_description(*, version=200, att_level=1, km_level=1, challenge=CHALLENGE, locked=True, boot=0,
                    patch=202611, rot=True, rot_in_software=False, app=True, app_id=None):
    root_of_trust = explicit(704, seq(octets(b'\x11' * 32), boolean(locked), enum(boot), octets(b'\x22' * 32)))
    hardware = [explicit(1, set_of(integer(2))), explicit(705, integer(150000))]
    software = [explicit(701, integer(1764500000000))]
    if patch is not None:
        hardware.append(explicit(706, integer(patch)))
    if rot:
        (software if rot_in_software else hardware).insert(0, root_of_trust)
    if app:
        software.append(explicit(709, app_id if app_id is not None else application_id()))
    hardware.append(explicit(718, integer(20261105)))
    return seq(integer(version), enum(att_level), integer(version), enum(km_level), octets(challenge),
               octets(b''), seq(*software), seq(*hardware))


# ---- certificates ----

def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.SERIAL_NUMBER, text)])


def make_cert(subject, issuer, key, signer, *, serial, ca=False, extension=None,
              start=datetime(2026, 1, 1, tzinfo=timezone.utc), end=datetime(2036, 1, 1, tzinfo=timezone.utc)):
    builder = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(_name(issuer))
               .public_key(key.public_key()).serial_number(serial).not_valid_before(start).not_valid_after(end))
    if ca:
        builder = builder.add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
    if extension is not None:
        builder = builder.add_extension(
            x509.UnrecognizedExtension(attestation.KEY_DESCRIPTION_OID, extension), critical=False)
    return builder.sign(signer, hashes.SHA256())


def der(cert):
    return cert.public_bytes(Encoding.DER)


ROOT_KEY = ec.generate_private_key(ec.SECP384R1())
INTER_KEY = ec.generate_private_key(ec.SECP256R1())
LEAF_KEY = ec.generate_private_key(ec.SECP256R1())
TEST_ROOT = make_cert('test-root', 'test-root', ROOT_KEY, ROOT_KEY, serial=0x0a01, ca=True)
TEST_ROOT_PEM = TEST_ROOT.public_bytes(Encoding.PEM).decode()
INTER = make_cert('test-intermediate', 'test-root', INTER_KEY, ROOT_KEY, serial=0x0b02, ca=True)


def chain(description=None, *, leaf_key=LEAF_KEY, leaf_start=None, leaf_end=None, extension=True):
    kwargs = {}
    if leaf_start:
        kwargs['start'] = leaf_start
    if leaf_end:
        kwargs['end'] = leaf_end
    ext = (description if description is not None else key_description()) if extension else None
    leaf = make_cert('leaf', 'test-intermediate', leaf_key, INTER_KEY, serial=0x0c03, extension=ext, **kwargs)
    return [der(leaf), der(INTER), der(TEST_ROOT)]


def check(chain_der, **overrides):
    args = dict(challenge=CHALLENGE, package=PACKAGE, signing_cert_sha256={SIGNER.hex()}, now=NOW)
    args.update(overrides)
    return attestation.verify(chain_der, **args)


class TestRoot(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(attestation, 'GOOGLE_ROOTS', (TEST_ROOT_PEM,))
        patcher.start()
        self.addCleanup(patcher.stop)


class GoodChains(TestRoot):
    def test_good_chain(self):
        v = check(chain())
        self.assertTrue(v.ok, v)
        self.assertEqual(v.code, 'ok')
        self.assertEqual(v.public_key_der, LEAF_KEY.public_key().public_bytes(Encoding.DER,
                                                                             PublicFormat.SubjectPublicKeyInfo))
        self.assertEqual((v.security_level, v.verified_boot_state, v.device_locked, v.os_patch_level, v.package),
                         ('TrustedEnvironment', 'Verified', True, 202611, PACKAGE))

    def test_strongbox_accepted_and_can_be_required(self):
        sb = chain(key_description(att_level=2, km_level=2))
        self.assertEqual(check(sb).security_level, 'StrongBox')
        self.assertTrue(check(sb, minimum_security='StrongBox').ok)
        self.assertEqual(check(chain(), minimum_security='StrongBox').code, 'security_level')

    def test_every_attestation_version_from_keymaster_4_to_keymint_4(self):
        for version in (3, 4, 100, 200, 300, 400):
            with self.subTest(version=version):
                self.assertTrue(check(chain(key_description(version=version))).ok)

    def test_rsa_leaf_key(self):
        rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        v = check(chain(leaf_key=rsa_key))
        self.assertTrue(v.ok, v)
        self.assertEqual(v.public_key_der, rsa_key.public_key().public_bytes(Encoding.DER,
                                                                            PublicFormat.SubjectPublicKeyInfo))

    def test_digest_and_datetime_normalised(self):
        colons = ':'.join(f'{b:02X}' for b in SIGNER)
        self.assertTrue(check(chain(), signing_cert_sha256={colons, 'ab' * 32}).ok)
        self.assertTrue(check(chain(), now=NOW.replace(tzinfo=None)).ok)

    def test_patch_level_met(self):
        self.assertTrue(check(chain(), minimum_patch_level=202611).ok)
        self.assertTrue(check(chain(), minimum_patch_level=20261101).ok)   # YYYYMMDD is read as its month

    def test_device_copy_of_root_expired_but_same_key_as_pinned_root(self):
        old_root = make_cert('test-root', 'test-root', ROOT_KEY, ROOT_KEY, serial=0x0a00, ca=True,
                             start=datetime(2016, 1, 1, tzinfo=timezone.utc),
                             end=datetime(2026, 5, 1, tzinfo=timezone.utc))
        good = chain()
        self.assertTrue(check(good[:2] + [der(old_root)]).ok)


class ChainFailures(TestRoot):
    def test_empty(self):
        self.assertEqual(check([]).code, 'chain_empty')
        self.assertEqual(check(['not bytes']).code, 'chain_empty')

    def test_malformed(self):
        self.assertEqual(check([b'\x30\x03junk']).code, 'chain_malformed')
        self.assertEqual(check(chain() * 4).code, 'chain_malformed')   # 12 certificates

    def test_reordered(self):
        good = chain()
        self.assertEqual(check(list(reversed(good))).code, 'chain_order')
        self.assertEqual(check([good[1], good[0], good[2]]).code, 'chain_order')

    def test_broken_signature(self):
        leaf = bytearray(chain()[0])
        leaf[-3] ^= 0x01   # inside the signature
        self.assertEqual(check([bytes(leaf)] + chain()[1:]).code, 'chain_signature')
        stranger = ec.generate_private_key(ec.SECP256R1())
        forged = make_cert('leaf', 'test-intermediate', LEAF_KEY, stranger, serial=7, extension=key_description())
        self.assertEqual(check([der(forged)] + chain()[1:]).code, 'chain_signature')

    def test_validity(self):
        expired = chain(leaf_end=datetime(2026, 6, 1, tzinfo=timezone.utc))
        self.assertEqual(check(expired).code, 'expired')
        self.assertEqual(check(chain(), now=datetime(2025, 6, 1, tzinfo=timezone.utc)).code, 'not_yet_valid')
        self.assertEqual(check(chain(), now=datetime(2037, 1, 1, tzinfo=timezone.utc)).code, 'expired')

    def test_untrusted_root(self):
        own_key = ec.generate_private_key(ec.SECP384R1())
        own_root = make_cert('test-root', 'test-root', own_key, own_key, serial=9, ca=True)
        own_inter = make_cert('test-intermediate', 'test-root', INTER_KEY, own_key, serial=10, ca=True)
        self.assertEqual(check([chain()[0], der(own_inter), der(own_root)]).code, 'untrusted_root')
        # a chain that stops at the intermediate: its last certificate is not a pinned root
        self.assertEqual(check(chain()[:2]).code, 'untrusted_root')
        # the pinned root's key in a certificate someone else signed: not self-signed, refused
        stranger = ec.generate_private_key(ec.SECP384R1())
        cross = make_cert('test-root', 'elsewhere', ROOT_KEY, stranger, serial=11, ca=True)
        self.assertEqual(check(chain()[:2] + [der(cross)]).code, 'untrusted_root')

    def test_revoked_serial(self):
        self.assertEqual(check(chain(), revoked={'b02'}).code, 'revoked')
        self.assertEqual(check(chain(), revoked={'0B02'}).code, 'revoked')   # case and leading zeros normalised
        self.assertEqual(check(chain(), revoked={'c03'}).code, 'revoked')
        self.assertTrue(check(chain(), revoked={'abc123'}).ok)


class DescriptionFailures(TestRoot):
    def code(self, **kwargs):
        overrides = kwargs.pop('overrides', {})
        return check(chain(key_description(**kwargs)), **overrides).code

    def test_extension_missing(self):
        self.assertEqual(check(chain(extension=False)).code, 'extension_missing')

    def test_extension_on_another_certificate(self):
        # A real attested key signing a certificate of its own making, with a forged description: refused.
        attested = make_cert('attested', 'test-intermediate', LEAF_KEY, INTER_KEY, serial=20, ca=True,
                             extension=key_description(locked=False, boot=2))
        fake_key = ec.generate_private_key(ec.SECP256R1())
        fake = make_cert('leaf', 'attested', fake_key, LEAF_KEY, serial=21, extension=key_description())
        self.assertEqual(check([der(fake), der(attested), der(INTER), der(TEST_ROOT)]).code, 'extension_not_leaf')

    def test_extension_malformed(self):
        self.assertEqual(check(chain(b'\x30\x05\x02\x01\x03')).code, 'extension_malformed')
        self.assertEqual(check(chain(key_description()[:-4])).code, 'extension_malformed')
        self.assertEqual(check(chain(key_description() + b'\x00')).code, 'extension_malformed')

    def test_old_attestation_version(self):
        self.assertEqual(self.code(version=2), 'attestation_version')

    def test_wrong_challenge(self):
        self.assertEqual(self.code(challenge=b'another challenge'), 'challenge_mismatch')
        self.assertEqual(self.code(overrides={'challenge': CHALLENGE + b'!'}), 'challenge_mismatch')

    def test_software_security_level(self):
        self.assertEqual(self.code(att_level=0, km_level=0), 'security_level')
        self.assertEqual(self.code(att_level=1, km_level=0), 'security_level')
        self.assertEqual(self.code(att_level=0, km_level=1), 'security_level')
        self.assertEqual(check(chain(key_description(att_level=0, km_level=0))).security_level, 'Software')

    def test_root_of_trust_only_counts_from_hardware(self):
        self.assertEqual(self.code(rot=False), 'root_of_trust_missing')
        self.assertEqual(self.code(rot_in_software=True), 'root_of_trust_missing')

    def test_unlocked_bootloader(self):
        v = check(chain(key_description(locked=False)))
        self.assertEqual((v.code, v.device_locked, v.public_key_der), ('device_unlocked', False, None))

    def test_boot_state(self):
        for state, name in ((1, 'SelfSigned'), (2, 'Unverified'), (3, 'Failed')):
            with self.subTest(state=name):
                v = check(chain(key_description(boot=state)))
                self.assertEqual((v.code, v.verified_boot_state), ('boot_state', name))

    def test_application_id(self):
        self.assertEqual(self.code(app=False), 'app_id_missing')
        self.assertEqual(self.code(app_id=octets(b'\x30\x01')), 'app_id_missing')
        self.assertEqual(self.code(app_id=application_id(packages=('org.example.other',))), 'package_mismatch')
        self.assertEqual(self.code(app_id=application_id(digests=(hashlib.sha256(b'x').digest(),))),
                         'signature_mismatch')
        shared = application_id(packages=('org.example.other', PACKAGE),
                                digests=(hashlib.sha256(b'x').digest(), SIGNER))
        self.assertEqual(self.code(app_id=shared), 'ok')

    def test_patch_level(self):
        self.assertEqual(self.code(patch=202401, overrides={'minimum_patch_level': 202501}), 'patch_level')
        self.assertEqual(self.code(patch=None, overrides={'minimum_patch_level': 202501}), 'patch_level_missing')
        self.assertEqual(self.code(patch=None), 'ok')   # not asked for, not needed

    def test_misuse_raises(self):
        good = chain()
        for overrides in ({'minimum_security': 'Software'}, {'challenge': b''}, {'package': ''},
                          {'signing_cert_sha256': set()}, {'signing_cert_sha256': {'abc'}}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                check(good, **overrides)


class Revocation(unittest.TestCase):
    def test_status_list(self):
        status = {'entries': {'2C8CDDDFD5EE0F3A': {'status': 'REVOKED', 'reason': 'KEY_COMPROMISE'},
                              'c8966fcb2fbb0d7': {'status': 'SUSPENDED'},
                              '00ab': {'status': 'SOMETHING_NEW'}}}
        self.assertEqual(attestation.revocation_serials(status), {'2c8cdddfd5ee0f3a', 'c8966fcb2fbb0d7', 'ab'})
        self.assertEqual(attestation.revocation_serials({'entries': {}}), set())
        for broken in ({}, {'entries': []}, [], None):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                attestation.revocation_serials(broken)


class GoogleSample(unittest.TestCase):
    """A real chain from Google's sample library, against the pinned Google roots (not patched)."""

    def chain(self):
        text = FIXTURE.read_text(encoding='ascii')
        pems = re.findall(r'-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----', text, re.S)
        return [der(x509.load_pem_x509_certificate(p.encode())) for p in pems]

    def test_real_chain_reaches_the_pinned_root_and_is_read(self):
        v = attestation.verify(self.chain(), challenge=b'abc', package='android',
                               signing_cert_sha256={'00' * 32}, now=datetime(2026, 6, 1, tzinfo=timezone.utc))
        # Signatures, dates, the 2016 root (matched by key to the pinned 2022 issue) and the description pass; the
        # sample phone was unlocked, so it stops there.
        self.assertEqual((v.code, v.security_level, v.device_locked, v.verified_boot_state, v.os_patch_level),
                         ('device_unlocked', 'TrustedEnvironment', False, 'Unverified', 201907))
        self.assertIsNone(v.public_key_der)

    def test_real_chain_wrong_challenge(self):
        v = attestation.verify(self.chain(), challenge=b'abd', package='android', signing_cert_sha256={'00' * 32},
                               now=datetime(2026, 6, 1, tzinfo=timezone.utc))
        self.assertEqual(v.code, 'challenge_mismatch')

    def test_real_application_id(self):
        leaf = x509.load_der_x509_certificate(self.chain()[0])
        raw = leaf.extensions.get_extension_for_oid(attestation.KEY_DESCRIPTION_OID).value.value
        description = attestation._key_description(raw)
        self.assertEqual(description['version'], 3)
        packages, digests = attestation._application_id(raw, description['software'][709])
        self.assertIn('com.android.settings', packages)
        self.assertEqual(digests, {'301aa3cb081134501c45f1422abc66c24224fd5ded5fdc8f17e697176fd866aa'})


class PinnedRoots(unittest.TestCase):
    def test_pinned_roots_are_googles_current_two(self):
        fingerprints = {hashlib.sha256(der(x509.load_pem_x509_certificate(p.encode()))).hexdigest()
                        for p in attestation.GOOGLE_ROOTS}
        self.assertEqual(fingerprints, {'cedb1cb6dc896ae5ec797348bce9286753c2b38ee71ce0fbe34a9a1248800dfc',
                                        '6d9db4ce6c5c0b293166d08986e05774a8776ceb525d9e4329520de12ba4bcc0'})

    def test_test_root_is_not_trusted_for_real(self):
        self.assertEqual(check(chain()).code, 'untrusted_root')

    def test_every_code_is_documented(self):
        source = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'attestation.py').read_text(encoding='utf-8')
        used = set(re.findall(r"Verdict\(False, '([a-z_]+)'", source))
        used |= set(re.findall(r"'([a-z_]+)' if any", source)) | {'chain_signature'}
        documented = set(re.findall(r'^  ([a-z_]+) {2,}', attestation.__doc__, re.M))
        self.assertEqual(used, documented)

    def test_no_frappe_import(self):
        source = (ROOT / 'erpnext_drive_integrations' / 'custom_hr' / 'attestation.py').read_text(encoding='utf-8')
        self.assertNotRegex(source, r'(?m)^\s*(import|from)\s+frappe')


if __name__ == '__main__':
    unittest.main()
