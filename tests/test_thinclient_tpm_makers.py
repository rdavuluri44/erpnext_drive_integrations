"""P366 conditions (b) and (e): the TPM maker's certificate of a thin client's endorsement key (tpm_makers.py).

The shipped makers' certificates are the ones recorded (SHA256SUMS, SOURCES.md) and all chain to a shipped root; an
EK certificate made by a test maker (root -> intermediate -> EK, the EK of the software TPM in
test_thinclient_tpm_proof) is trusted by the maker's certificate, and every other case is "pinned by key", never a
refusal. On CI the same check runs on the certificate swtpm's own test CA writes into a software TPM (that file's
SoftwareTpm class).
"""
import datetime
import hashlib
import sys
import unittest
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from erpnext_drive_integrations.private_network import tpm_makers as M  # noqa: E402
from erpnext_drive_integrations.private_network import tpm_proof as P  # noqa: E402
from test_thinclient_tpm_proof import SoftTpm  # noqa: E402

ROOTS = ROOT / 'erpnext_drive_integrations/private_network/tpm_roots'
AIA_URL = 'http://pki.infineon.com/TestMakerCA/TestMakerCA.crt'


def name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text), x509.NameAttribute(NameOID.ORGANIZATION_NAME,
                                                                                           'Test TPM maker')])


def certificate(subject, issuer, key, signer, ca, aia=None, ski=True):
    now = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key)
               .serial_number(x509.random_serial_number()).not_valid_before(now)
               .not_valid_after(now + datetime.timedelta(days=3650))
               .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ski:
        builder = builder.add_extension(x509.SubjectKeyIdentifier.from_public_key(key), critical=False)
    if aia:
        builder = builder.add_extension(x509.AuthorityInformationAccess([x509.AccessDescription(
            AuthorityInformationAccessOID.CA_ISSUERS, x509.UniformResourceIdentifier(aia))]), critical=False)
    return builder.sign(signer, hashes.SHA256()).public_bytes(serialization.Encoding.DER)


class TestMaker:
    """A maker's root (EC) and intermediate (RSA), and the EK certificate for a software TPM."""

    def __init__(self, aia=None):
        self.root_key = ec.generate_private_key(ec.SECP384R1())
        self.inter_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.root = certificate(name('Test TPM Root'), name('Test TPM Root'), self.root_key.public_key(),
                                self.root_key, True)
        self.inter = certificate(name('Test TPM EK CA'), name('Test TPM Root'), self.inter_key.public_key(),
                                 self.root_key, True)
        self.tpm = SoftTpm()
        self.ek_area = P.check_ek(self.tpm.tpm2b(self.tpm.ek))
        self.ek_cert = certificate(name('TPM EK'), name('Test TPM EK CA'), self.tpm.ek_key.public_key(),
                                   self.inter_key, False, aia=aia)

    def store(self, inter=True):
        store = M.Store()
        store.add(M.parse(self.root), 'Test maker', True)
        if inter:
            store.add(M.parse(self.inter), 'Test maker', False)
        return store


class Shipped(unittest.TestCase):
    def test_the_files_are_the_recorded_ones(self):
        sums = {}
        for line in (ROOTS / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
            digest, path = line.split('  ', 1)
            sums[path] = digest
        files = {p.relative_to(ROOTS).as_posix() for p in ROOTS.rglob('*') if p.is_file()} - {'SHA256SUMS',
                                                                                              'SOURCES.md'}
        self.assertEqual(set(sums), files)
        for path, digest in sums.items():
            self.assertEqual(hashlib.sha256((ROOTS / path).read_bytes()).hexdigest(), digest, path)
        self.assertIn('df1693d826ba89967f3cbf96d6b3fdcf6ff25c2f802032355b636bb93fa4a96b',
                      (ROOTS / 'SOURCES.md').read_text(encoding='utf-8'))

    def test_each_maker_has_roots_and_every_intermediate_chains_to_one(self):
        store = M.Store.folder()
        self.assertEqual(len(store.certs), len([p for p in ROOTS.rglob('*') if p.is_file()]) - 2,
                         'every shipped file is read, the makers\' own odd ones too')
        for maker in M.MAKERS:
            self.assertTrue([c for c in store.certs if c['maker'] == maker and c['root']], maker)
        for cert in store.certs:
            if cert['root']:
                continue
            at, steps = cert, 0
            while not at['root'] and steps < M.DEPTH_MAX:
                at = next(i for i in store.issuers(at) if M.signed_by(at, i))
                steps += 1
            self.assertTrue(at['root'])


class Check(unittest.TestCase):
    def test_a_chain_to_a_makers_root_is_trusted_by_the_maker(self):
        t = TestMaker()
        self.assertEqual(M.check(t.ek_cert, t.ek_area, store=t.store(), fetcher=None),
                         {'trust': 'maker', 'maker': 'Test maker', 'why': 'maker_certificate'})

    def test_an_intermediate_is_fetched_from_the_makers_address(self):
        t = TestMaker(aia=AIA_URL)
        asked = []
        got = M.check(t.ek_cert, t.ek_area, store=t.store(inter=False),
                      fetcher=lambda url: asked.append(url) or t.inter)
        self.assertEqual((got['trust'], got['maker']), ('maker', 'Test maker'))
        self.assertEqual(asked, [AIA_URL])

    def test_every_other_case_is_pinned_by_key(self):
        t = TestMaker(aia=AIA_URL)
        other = TestMaker()
        bad_inter = certificate(name('Test TPM EK CA'), name('Test TPM Root'), other.inter_key.public_key(),
                                other.root_key, True)
        wrong = M.Store()
        wrong.add(M.parse(t.root), 'Test maker', True)
        wrong.add(M.parse(bad_inter), 'Test maker', False)
        self_signed = certificate(name('Test TPM EK CA'), name('Test TPM EK CA'), t.inter_key.public_key(),
                                  t.inter_key, True)
        cases = [
            ((b'', t.ek_area, t.store(), None), 'no_certificate'),
            ((b'\x30\x03junk', t.ek_area, t.store(), None), 'certificate_unreadable'),
            ((other.ek_cert, t.ek_area, other.store(), None), 'certificate_other_key'),
            ((TestMaker().ek_cert, TestMaker().ek_area, M.Store(), None), 'certificate_other_key'),
            ((t.ek_cert, t.ek_area, t.store(inter=False), lambda url: None), 'chain_unreachable'),
            ((t.ek_cert, t.ek_area, wrong, None), 'chain_invalid'),
            ((t.ek_cert, t.ek_area, t.store(inter=False), lambda url: other.inter), 'chain_invalid'),
            # a certificate fetched from an address is never a root, even one that signed the EK certificate
            ((t.ek_cert, t.ek_area, M.Store(), lambda url: self_signed), 'unknown_maker'),
        ]
        for (cert, area, store, fetcher), why in cases:
            self.assertEqual(M.check(cert, area, store=store, fetcher=fetcher), {'trust': 'key', 'maker': '',
                                                                                'why': why}, why)
        mine = TestMaker()
        self.assertEqual(M.check(mine.ek_cert, mine.ek_area, store=M.Store(), fetcher=None)['why'], 'unknown_maker')
        self.assertEqual(M.check(mine.ek_cert, mine.ek_area)['why'], 'unknown_maker', 'not one of the shipped makers')

    def test_a_makers_odd_certificate_is_read(self):
        t = TestMaker()
        self.assertEqual(M.check(t.ek_cert + b'\x00\x00', t.ek_area, store=t.store(), fetcher=None)['trust'], 'maker')
        pem = b'-----BEGIN CERTIFICATE-----\n' + __import__('base64').encodebytes(t.ek_cert) + \
            b'-----END CERTIFICATE-----\n'
        self.assertEqual(M.parse(pem)['spki'], M.parse(t.ek_cert)['spki'])
        self.assertEqual(M.parse(b'Certificate:\n  Subject: CN=x\n' + pem)['spki'], M.parse(t.ek_cert)['spki'])

    def test_only_the_makers_hosts_are_asked(self):
        for url in ('http://pki.infineon.com/a.crt', 'https://ftpm.amd.com/pki/aia/X', 'http://tsci.intel.com/c',
                    'http://www.nuvoton.com/security/x.cer', 'http://sw-center.st.com/x.crt'):
            self.assertTrue(M.allowed(url), url)
        for url in ('http://169.254.169.254/latest', 'http://localhost/x', 'file:///etc/passwd',
                    'http://intel.com.example.org/x', 'ftp://pki.infineon.com/x', 'http://notintel.com/x', ''):
            self.assertFalse(M.allowed(url), url)
        self.assertIsNone(M.fetch('http://127.0.0.1:9/x'))
        self.assertIsNone(M._NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'http://127.0.0.1/'))


if __name__ == '__main__':
    unittest.main()
