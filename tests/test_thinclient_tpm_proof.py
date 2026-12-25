"""P366 steps 1-4 (owner, 23 December 2026: "steps 3 and 4 on from day 1 / we do this way"): a thin client proves
itself with its PC's TPM 2.0.

Four parts, each with the real code:
  - the server's checks (tpm_proof), against a TPM made in software here (its EK and AK, ActivateCredential, a quote
    signed by the AK), with one test per refusal code, in the fixed order;
  - the thin client's side (tctpm): the same six code letters and quote value as the server, the proof's two calls,
    and quiet failures;
  - thinclient-tailnet: a PC its TPM approved shows no approval page; any other result shows today's page, the code
    ending in the TPM's six; a start with its saved node renews;
  - the approval service's /renew;
  - and, on CI's Linux, the whole proof with tpm2-tools on a software TPM (swtpm), so the files the tools write and
    read are the ones the server makes and checks.
"""
import base64
import datetime
import hashlib
import hmac
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
try:
    from cryptography.hazmat.decrepit.ciphers.modes import CFB
except ImportError:
    from cryptography.hazmat.primitives.ciphers.modes import CFB

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LIB = ROOT / 'integrations/thinclient/rootfs/usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
from erpnext_drive_integrations.private_network import tpm_proof as P  # noqa: E402
import tctpm  # noqa: E402

NAME, MKEY, CODE = 'tc-a1b2c3', '185f9df460a383c487f43f14e18c1750', 'LAzpnEyHxUd6DONgq7bDVkLW'
CMDLINE = ('initrd=\\EFI\\thinclient\\slots\\A\\initrd.img boot=live components quiet panic=10 '
           'live-media=/dev/disk/by-label/TC_A tc_slot=A tc_boot=current tc_loader=sdboot')
EFI_GLOBAL = bytes.fromhex('61dfe48bca93d211aa0d00e098032b8c')


def h(text):
    return hashlib.sha256(text.encode()).digest()


# ---------- a TPM made in software ----------

def tpmt_rsa(key, attributes, policy=b'', symmetric=(P.TPM_ALG_NULL,), scheme=(P.TPM_ALG_NULL,)):
    numbers = key.public_key().public_numbers()
    out = struct.pack('>HHI', P.TPM_ALG_RSA, P.TPM_ALG_SHA256, attributes) + struct.pack('>H', len(policy)) + policy
    out += b''.join(struct.pack('>H', v) for v in symmetric) + b''.join(struct.pack('>H', v) for v in scheme)
    modulus = numbers.n.to_bytes(256, 'big')
    return out + struct.pack('>HI', 2048, 0) + struct.pack('>H', len(modulus)) + modulus


EK_ATTRIBUTES = P.FIXED_TPM | P.FIXED_PARENT | P.SENSITIVE_ORIGIN | P.ADMIN_WITH_POLICY | P.RESTRICTED | P.DECRYPT
AK_ATTRIBUTES = P.FIXED_TPM | P.FIXED_PARENT | P.SENSITIVE_ORIGIN | P.RESTRICTED | P.SIGN | (1 << 6)


class SoftTpm:
    """An EK and an AK as a TPM makes them, TPM2_ActivateCredential and TPM2_Quote, in Python."""

    def __init__(self):
        self.ek_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.ak_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.ek = tpmt_rsa(self.ek_key, EK_ATTRIBUTES, P.EK_POLICY, (P.TPM_ALG_AES, 128, P.TPM_ALG_CFB))
        self.ak = tpmt_rsa(self.ak_key, AK_ATTRIBUTES, scheme=(P.TPM_ALG_RSASSA, P.TPM_ALG_SHA256))

    def tpm2b(self, blob):
        return struct.pack('>H', len(blob)) + blob

    def ak_name(self):
        return struct.pack('>H', P.TPM_ALG_SHA256) + hashlib.sha256(self.ak).digest()

    def ek_name(self):
        return struct.pack('>H', P.TPM_ALG_SHA256) + hashlib.sha256(self.ek).digest()

    def signer(self):
        """What a TPM puts in a quote as its signer: the AK's qualified name (under the EK, endorsement hierarchy)."""
        qn = struct.pack('>I', 0x4000000B)
        for child in (self.ek_name(), self.ak_name()):
            qn = struct.pack('>H', P.TPM_ALG_SHA256) + hashlib.sha256(qn + child).digest()
        return qn

    def activate(self, credential_file, ak_name=None):
        magic, version = struct.unpack('>II', credential_file[:8])
        assert (magic, version) == (P.CREDENTIAL_MAGIC, 1)
        size = struct.unpack('>H', credential_file[8:10])[0]
        id_object = credential_file[10:10 + size]
        rest = credential_file[10 + size:]
        encrypted_seed = rest[2:2 + struct.unpack('>H', rest[:2])[0]]
        seed = self.ek_key.decrypt(encrypted_seed, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),
                                                                algorithm=hashes.SHA256(), label=b'IDENTITY\0'))
        name = ak_name or self.ak_name()
        outer_size = struct.unpack('>H', id_object[:2])[0]
        outer, enc_identity = id_object[2:2 + outer_size], id_object[2 + outer_size:]
        hmac_key = P.kdfa(seed, b'INTEGRITY', b'', b'', 256)
        if not hmac.compare_digest(hmac.new(hmac_key, enc_identity + name, hashlib.sha256).digest(), outer):
            raise ValueError('TPM_RC_INTEGRITY')
        sym = P.kdfa(seed, b'STORAGE', name, b'', 128)
        plain = Cipher(algorithms.AES(sym), CFB(b'\0' * 16)).decryptor().update(enc_identity)
        return plain[2:2 + struct.unpack('>H', plain[:2])[0]]

    def quote(self, extra, pcr_values, pcrs=P.QUOTED_PCRS, key=None, signer=None):
        bits = bytearray(3)
        for pcr in pcrs:
            bits[pcr // 8] |= 1 << (pcr % 8)
        digest = hashlib.sha256(b''.join(pcr_values[p] for p in pcrs)).digest()
        attest = struct.pack('>IH', P.TPM_GENERATED, P.TPM_ST_ATTEST_QUOTE) + self.tpm2b(signer or self.signer())
        attest += self.tpm2b(extra) + struct.pack('>QIIB', 1, 2, 3, 1) + struct.pack('>Q', 7)
        attest += struct.pack('>I', 1) + struct.pack('>HB', P.TPM_ALG_SHA256, 3) + bytes(bits) + self.tpm2b(digest)
        signature = (key or self.ak_key).sign(attest, padding.PKCS1v15(), hashes.SHA256())
        return attest, struct.pack('>HH', P.TPM_ALG_RSASSA, P.TPM_ALG_SHA256) + self.tpm2b(signature)


# ---------- a start log ----------

def event(pcr, kind, digest, data=b''):
    return struct.pack('<III', pcr, kind, 1) + struct.pack('<H', 0x000b) + digest + struct.pack('<I', len(data)) + data


def tag(name):
    return b'\x01\x02\x03\x04' + struct.pack('<I', len(name) + 1) + name + b'\0'


def secure_boot(on=True):
    name = 'SecureBoot'.encode('utf-16-le')
    value = b'\x01' if on else b'\x00'
    return EFI_GLOBAL + struct.pack('<QQ', len('SecureBoot'), 1) + name + value


def start_log(shim, loader, kernel, cmdline, initrd, firmware=(), sb=True):
    spec = b'Spec ID Event03\0' + b'\0' * 8 + struct.pack('<I', 1) + struct.pack('<HH', 0x000b, 32) + b'\0'
    blob = struct.pack('<II', 0, 3) + b'\0' * 20 + struct.pack('<I', len(spec)) + spec
    data = secure_boot(sb)
    events = [(4, 0x80000007, h('Calling EFI Application from Boot Option'), b''), (4, 0x4, h('separator'), b''),
              (7, P.EV_EFI_VARIABLE_DRIVER_CONFIG, hashlib.sha256(data).digest(), data), (7, 0x4, h('sep'), b''),
              (7, 0x800000e0, h('db entry'), b'')]
    events += [(4, P.EV_EFI_BOOT_SERVICES_APPLICATION, d, b'') for d in firmware]
    events += [(4, P.EV_EFI_BOOT_SERVICES_APPLICATION, d, b'') for d in (shim, loader, kernel)]
    events += [(9, P.EV_EVENT_TAG, cmdline, tag(b'LOADED_IMAGE::LoadOptions')),
               (9, P.EV_EVENT_TAG, initrd, tag(b'Linux initrd'))]
    for pcr, kind, digest, extra in events:
        blob += event(pcr, kind, digest, extra)
    return blob + b'\0' * 16


RELEASED = [{'version': '20261224-cd6037f', 'shim': h('shim').hex(), 'loader': h('sdboot').hex(),
             'kernel': h('kernel').hex(), 'initrd': h('initrd').hex(),
             'cmdline': 'boot=live components quiet'}]


class Fixture:
    def __init__(self, code=CODE):
        self.tpm = SoftTpm()
        self.ek_area, self.ak_area = P.check_ek(self.tpm.tpm2b(self.tpm.ek)), P.check_ak(self.tpm.tpm2b(self.tpm.ak))
        self.secret = os.urandom(32)
        self.challenge = {'secret_sha256': hashlib.sha256(self.secret).hexdigest(),
                          'ak': base64.b64encode(self.tpm.tpm2b(self.tpm.ak)).decode(), 'code': code,
                          'ek_name': self.tpm.ek_name().hex(),
                          'machine_key': MKEY, 'name': NAME, 'at': 1000.0}
        self.log = start_log(h('shim'), h('sdboot'), h('kernel'), P.cmdline_digest(CMDLINE), h('initrd'))

    def quote(self, log=None, extra=None, **kw):
        events = P.parse_log(log or self.log)
        values = {p: P.replay(events, p) for p in P.QUOTED_PCRS}
        extra = extra if extra is not None else P.nonce(self.secret, self.challenge['code'], MKEY, NAME)
        return self.tpm.quote(extra, values, **kw)

    def verify(self, released=RELEASED, log=None, cmdline=CMDLINE, secret=None, quote=None, now=1010.0, **kw):
        attest, signature = quote or self.quote(log=log)
        return P.verify(self.challenge, secret or self.secret, attest, signature, log or self.log, cmdline,
                        released, now=now, **kw)


class Credential(unittest.TestCase):
    def test_only_the_tpm_of_that_ek_opens_it_and_only_for_that_ak(self):
        f = Fixture()
        id_object, seed = P.make_credential(f.ek_area, P.name(f.ak_area), f.secret)
        blob = P.credential_file(id_object, seed)
        self.assertEqual(f.tpm.activate(blob), f.secret)
        with self.assertRaises(ValueError, msg='another key named: the TPM refuses'):
            f.tpm.activate(blob, ak_name=b'\x00\x0b' + b'\x11' * 32)
        other = SoftTpm()
        with self.assertRaises(ValueError, msg='another TPM cannot open the seed'):
            other.activate(blob)

    def test_kdfa_matches_the_tpm_reference(self):
        # TPM 2.0 Part 1, 11.4.10.2: counter || label || 00 || contextU || contextV || L, HMAC-SHA256
        key = bytes(range(32))
        want = hmac.new(key, struct.pack('>I', 1) + b'STORAGE\0' + b'U' + b'V' + struct.pack('>I', 128),
                        hashlib.sha256).digest()[:16]
        self.assertEqual(P.kdfa(key, b'STORAGE', b'U', b'V', 128), want)
        self.assertEqual(len(P.kdfa(key, b'INTEGRITY', b'', b'', 256)), 32)


class Keys(unittest.TestCase):
    def test_a_standard_ek_and_an_attestation_key_pass(self):
        f = Fixture()
        self.assertEqual(f.ek_area['bits'], 2048)
        self.assertEqual(len(P.tpm_id(f.ek_area)), 64)
        self.assertRegex(P.tpm_code(f.ek_area), r'^[A-Z2-7]{6}$')

    def test_an_ek_not_from_the_standard_template_is_refused(self):
        t = SoftTpm()
        for blob in (tpmt_rsa(t.ek_key, EK_ATTRIBUTES, b'\x00' * 32, (P.TPM_ALG_AES, 128, P.TPM_ALG_CFB)),
                     tpmt_rsa(t.ek_key, EK_ATTRIBUTES & ~P.FIXED_TPM, P.EK_POLICY, (P.TPM_ALG_AES, 128, P.TPM_ALG_CFB)),
                     tpmt_rsa(t.ek_key, EK_ATTRIBUTES | P.SIGN, P.EK_POLICY, (P.TPM_ALG_AES, 128, P.TPM_ALG_CFB))):
            with self.assertRaises(P.Refused) as got:
                P.check_ek(blob)
            self.assertEqual(got.exception.code, 'ek_not_standard')
        with self.assertRaises(P.Refused) as got:
            P.check_ek(b'\x00\x05junk!')
        self.assertEqual(got.exception.code, 'ek_malformed')

    def test_an_ak_that_can_leave_the_tpm_or_decrypt_is_refused(self):
        t = SoftTpm()
        for attributes in (AK_ATTRIBUTES & ~P.FIXED_TPM, AK_ATTRIBUTES & ~P.RESTRICTED, AK_ATTRIBUTES | P.DECRYPT):
            with self.assertRaises(P.Refused) as got:
                P.check_ak(tpmt_rsa(t.ak_key, attributes, scheme=(P.TPM_ALG_RSASSA, P.TPM_ALG_SHA256)))
            self.assertEqual(got.exception.code, 'ak_not_attestation')

    def test_the_thin_client_makes_the_same_six_letters_and_quote_value(self):
        f = Fixture()
        self.assertEqual(tctpm.code_letters(f.tpm.tpm2b(f.tpm.ek)), P.tpm_code(f.ek_area))
        self.assertEqual(tctpm.code_letters(f.tpm.ek), P.tpm_code(f.ek_area), 'with or without its size')
        self.assertEqual(tctpm.nonce(f.secret, CODE, MKEY, NAME), P.nonce(f.secret, CODE, MKEY, NAME))
        self.assertEqual(tctpm.CODE_PREFIX, P.CODE_PREFIX)
        self.assertEqual(tctpm.NONCE_PREFIX, P.NONCE_PREFIX)


class Verify(unittest.TestCase):
    """One test per refusal code, in the order the checks run."""

    def refused(self, code, **kw):
        f = kw.pop('fixture', None) or Fixture()
        with self.assertRaises(P.Refused) as got:
            f.verify(**kw)
        self.assertEqual(got.exception.code, code)

    def test_a_proof_of_a_released_start_passes(self):
        got = Fixture().verify()
        self.assertEqual(got['start']['kernel'], h('kernel').hex())
        self.assertEqual(got['start']['firmware'], [])

    def test_challenge_unknown(self):
        self.refused('challenge_unknown', now=1000.0 + P.CHALLENGE_SECONDS + 1)

    def test_secret_mismatch(self):
        self.refused('secret_mismatch', secret=b'\x00' * 32)

    def test_quote_malformed(self):
        f = Fixture()
        attest, signature = f.quote()
        self.refused('quote_malformed', fixture=f, quote=(attest[:20], signature))

    def test_quote_signer(self):
        f = Fixture()
        self.refused('quote_signer', fixture=f, quote=f.quote(signer=b'\x00\x0b' + b'\x22' * 32))
        # a quote names its signer by the AK's qualified name (under the EK), never by its plain name (swtpm, 24 Dec)
        f = Fixture()
        self.refused('quote_signer', fixture=f, quote=f.quote(signer=f.tpm.ak_name()))

    def test_quote_signature(self):
        f = Fixture()
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.refused('quote_signature', fixture=f, quote=f.quote(key=other))

    def test_quote_nonce(self):
        f = Fixture()
        self.refused('quote_nonce', fixture=f, quote=f.quote(extra=P.nonce(f.secret, 'another', MKEY, NAME)))

    def test_quote_pcrs(self):
        f = Fixture()
        self.refused('quote_pcrs', fixture=f, quote=f.quote(pcrs=(7,)))

    def test_log_malformed(self):
        f = Fixture()
        self.refused('log_malformed', fixture=f, quote=f.quote(), log=b'\x00' * 40)

    def test_log_mismatch(self):
        f = Fixture()
        other = start_log(h('shim'), h('sdboot'), h('kernel-2'), P.cmdline_digest(CMDLINE), h('initrd'))
        self.refused('log_mismatch', fixture=f, quote=f.quote(), log=other)

    def test_secure_boot_off(self):
        f = Fixture()
        f.log = start_log(h('shim'), h('sdboot'), h('kernel'), P.cmdline_digest(CMDLINE), h('initrd'), sb=False)
        self.refused('secure_boot_off', fixture=f)

    def test_start_programs_kernel_initrd_cmdline(self):
        for parts, code in (((h('shim-x'), h('sdboot'), h('kernel'), h('initrd')), 'start_programs'),
                            ((h('shim'), h('sdboot'), h('kernel-x'), h('initrd')), 'start_kernel'),
                            ((h('shim'), h('sdboot'), h('kernel'), h('initrd-x')), 'start_initrd')):
            f = Fixture()
            shim, loader, kernel, initrd = parts
            f.log = start_log(shim, loader, kernel, P.cmdline_digest(CMDLINE), initrd)
            self.refused(code, fixture=f)
        f = Fixture()
        self.refused('start_cmdline', fixture=f, cmdline=CMDLINE + ' init=/bin/sh')
        tool = CMDLINE + ' tc_mode=reset'
        f = Fixture()
        f.log = start_log(h('shim'), h('sdboot'), h('kernel'), P.cmdline_digest(tool), h('initrd'))
        self.refused('start_cmdline', fixture=f, cmdline=tool)

    def test_the_firmwares_own_programs_only_as_approved(self):
        f = Fixture()
        f.log = start_log(h('shim'), h('sdboot'), h('kernel'), P.cmdline_digest(CMDLINE), h('initrd'),
                          firmware=[h('vendor tool')])
        self.refused('start_programs', fixture=f)
        self.assertEqual(f.verify(firmware_ok=[h('vendor tool').hex()])['start']['firmware'], [h('vendor tool').hex()])

    def test_a_secure_boot_update_needs_no_approval(self):
        # condition (c): PCR 7 may change (new db or dbx); the quote and the log still have to agree
        f = Fixture()
        self.assertTrue(f.verify())

    def test_without_a_released_list_only_the_proof_is_checked(self):
        f = Fixture()
        f.log = start_log(h('shim-x'), h('sdboot'), h('kernel'), P.cmdline_digest(CMDLINE), h('initrd'))
        self.assertEqual(f.verify(released=None)['start']['shim'], h('shim-x').hex())

    def test_a_released_entry(self):
        entry = P.released_entry({'version': '20261224-cd6037f', 'shim': 'A' * 64, 'loader': 'b' * 64,
                                  'kernel': 'c' * 64, 'initrd': 'd' * 64,
                                  'cmdline': 'boot=live components quiet panic=10 vt.global_cursor_default=0'})
        self.assertEqual(entry['cmdline'], 'boot=live components quiet')
        self.assertEqual(entry['shim'], 'a' * 64)
        for bad in ({'version': 'x'}, dict(entry, kernel='zz'), dict(entry, cmdline='boot=live tc_mode=reset')):
            with self.assertRaises(ValueError):
                P.released_entry(bad)


# ---------- the thin client's side ----------

class Answer:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def read(self):
        return json.dumps(self.body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ThinClientProve(unittest.TestCase):
    """tctpm.prove with the TPM commands and the ERP faked: what it sends, and that it never raises."""

    def setUp(self):
        self.f = Fixture()
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        log = self.work / 'log'
        log.write_bytes(self.f.log)
        cmd = self.work / 'cmdline'
        cmd.write_text(CMDLINE + '\n', encoding='utf-8')
        for name, value in (('WORK', str(self.work / 'tpm')), ('EVENT_LOG', str(log)), ('CMDLINE', str(cmd))):
            patch = mock.patch.object(tctpm, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        mock.patch.object(tctpm, 'available', return_value=True).start()
        self.addCleanup(mock.patch.stopall)
        self.sent = []

    def fake_tools(self):
        f = self.f

        def keys():
            return f.tpm.tpm2b(f.tpm.ek), f.tpm.tpm2b(f.tpm.ak)

        def quote(extra):
            events = P.parse_log(f.log)
            return f.tpm.quote(extra, {p: P.replay(events, p) for p in P.QUOTED_PCRS})
        return mock.patch.multiple(tctpm, keys=keys, activate=f.tpm.activate, quote=quote,
                                   ek_certificate=mock.Mock(return_value=b''), facts=mock.Mock(return_value={}))

    def opener(self, request, timeout=None):
        fields = dict(__import__('urllib.parse').parse.parse_qsl(request.data.decode()))
        self.sent.append((request.full_url, fields))
        if request.full_url.endswith('.challenge'):
            ek_area, ak_area = P.check_ek(base64.b64decode(fields['ek'])), P.check_ak(base64.b64decode(fields['ak']))
            self.f.challenge.update(code=fields['code'], ak=fields['ak'], ek_name=P.name(ek_area).hex())
            id_object, seed = P.make_credential(ek_area, P.name(ak_area), self.f.secret)
            return Answer({'message': {'ok': True, 'id': 'c' * 32,
                                       'credential': base64.b64encode(P.credential_file(id_object, seed)).decode()}})
        got = P.verify(self.f.challenge, base64.b64decode(fields['secret']), base64.b64decode(fields['quote']),
                       base64.b64decode(fields['signature']), base64.b64decode(fields['log']), fields['cmdline'],
                       RELEASED, now=1010.0)
        self.assertTrue(got)
        return Answer({'message': {'ok': True, 'result': 'approved', 'tpm': P.tpm_code(self.f.ek_area)}})

    def test_both_halves_and_the_server_accepts_what_the_pc_sends(self):
        with self.fake_tools():
            got = tctpm.prove('https://desk.example.com/app', NAME, MKEY, 'LAzp nEyH xUd6 DONg q7bD VkLW',
                              opener=self.opener, log=lambda text: None)
        self.assertEqual(got['result'], 'approved')
        self.assertEqual(got['tpm'], P.tpm_code(self.f.ek_area))
        self.assertEqual([u for u, _ in self.sent], [
            'https://desk.example.com/api/method/erpnext_drive_integrations.private_network.tpm.challenge',
            'https://desk.example.com/api/method/erpnext_drive_integrations.private_network.tpm.prove'])
        self.assertEqual(self.sent[0][1]['code'], CODE)
        self.assertEqual(self.sent[1][1]['cmdline'], CMDLINE)

    def test_a_refusal_or_no_erp_is_quiet_and_keeps_the_six_letters(self):
        def refusing(request, timeout=None):
            import urllib.error
            raise urllib.error.HTTPError(request.full_url, 417, 'x', {}, __import__('io').BytesIO(
                json.dumps({'code': 'start_kernel'}).encode()))
        logged = []
        with self.fake_tools():
            got = tctpm.prove('https://desk.example.com', NAME, MKEY, CODE, opener=refusing, log=logged.append)
            self.assertEqual((got['result'], got['code']), ('failed', 'start_kernel'))
            self.assertEqual(got['tpm'], P.tpm_code(self.f.ek_area))
            got = tctpm.prove('', NAME, MKEY, CODE, opener=refusing, log=logged.append)
        self.assertEqual(got['code'], 'no_erp')
        with mock.patch.object(tctpm, 'available', return_value=False):
            self.assertEqual(tctpm.prove('https://desk.example.com', NAME, MKEY, CODE)['code'], 'no_tpm')

    def test_the_facts_of_step_1(self):
        text = ('TPM2_PT_FAMILY_INDICATOR:\n  raw: 0x322E3000\n  value: "2.0"\nTPM2_PT_MANUFACTURER:\n'
                '  raw: 0x494E5443\n  value: "INTC"\nTPM2_PT_VENDOR_STRING_1:\n  raw: 0x496E7465\n'
                'TPM2_PT_VENDOR_STRING_2:\n  raw: 0x6C000000\nTPM2_PT_FIRMWARE_VERSION_1:\n  raw: 0x258000A\n')
        with mock.patch.object(tctpm, 'tool', return_value=text):
            self.assertEqual(tctpm.facts(), {'manufacturer': 'INTC', 'vendor': 'Intel', 'firmware': '600.10',
                                             'kind': 'firmware'})


# ---------- thinclient-tailnet ----------

def load_tailnet(root):
    os.environ.update(THINCLIENT_TAILNET_CONF=str(root / 'tailnet.json'), THINCLIENT_DATA=str(root / 'data'),
                      THINCLIENT_RUN=str(root / 'run'), THINCLIENT_LIB=str(LIB),
                      THINCLIENT_DESK_URL_FILE=str(root / 'desk-url'))
    (root / 'run').mkdir(exist_ok=True)
    (root / 'desk-url').write_text('https://desk.example.com/\n', encoding='utf-8')
    path = ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet'
    loader = importlib.machinery.SourceFileLoader('thinclient_tailnet_p366', str(path))
    spec = importlib.util.spec_from_loader('thinclient_tailnet_p366', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class TailnetWait(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.mod = load_tailnet(self.root)

    def wait(self, result, joins_after=2):
        states = iter([{'BackendState': 'NeedsLogin', 'AuthURL': f'https://vpn.example.com/register/{CODE}'}]
                      * joins_after + [{'BackendState': 'Running'}] * 5)
        shown, pages = [], []
        proc = mock.Mock()
        proc.poll.return_value = None

        def serve(get_code):
            shown.append(get_code)
            return mock.Mock()
        with mock.patch.multiple(self.mod, status=lambda: next(states), kiosk=lambda on: pages.append(on),
                                 serve_approval=serve, announcer=mock.Mock(return_value=mock.Mock()),
                                 tpm_proof=mock.Mock(return_value={'result': result, 'tpm': 'ABCDEF', 'code': ''}),
                                 pending_code=mock.Mock(return_value='')), \
                mock.patch.object(self.mod.subprocess, 'Popen', return_value=proc), \
                mock.patch.object(self.mod.time, 'sleep'):
            self.mod.wait_for_approval(['tailscale', 'up', '--hostname=' + NAME, '--timeout=90s'], 'https://vpn')
        return pages, shown[0]()

    def test_a_pc_its_tpm_approved_shows_no_approval_page(self):
        pages, _ = self.wait('approved')
        self.assertNotIn(True, pages)

    def test_any_other_result_shows_todays_page_with_the_tpms_six_at_the_end(self):
        for result in ('recorded', 'failed'):
            pages, code = self.wait(result)
            self.assertEqual(pages[0], True)
            self.assertEqual(code, 'LAzp nEyH xUd6 DONg q7bD VkLW ABCD EF')

    def test_approved_but_not_joined_in_time_shows_the_page(self):
        clock = [0.0]

        def later():
            clock[0] += 30
            return clock[0]
        with mock.patch.object(self.mod.time, 'monotonic', side_effect=later):
            pages, _ = self.wait('approved', joins_after=6)
        self.assertIn(True, pages)

    def test_no_tpm_no_six(self):
        self.assertEqual(self.mod.shown_code({'code': 'ABCD EFGH', 'tpm': ''}), 'ABCD EFGH')
        self.assertEqual(self.mod.shown_code({'code': '', 'tpm': 'ABCDEF'}), '')

    def test_a_desk_never_proves_itself(self):
        with mock.patch.object(self.mod.tcdesks, 'desk_number', return_value=2), \
                mock.patch.object(self.mod.tctpm, 'prove') as prove:
            self.assertEqual(self.mod.tpm_proof(NAME)['code'], 'no_tpm')
        prove.assert_not_called()

    def test_a_start_with_its_saved_node_renews(self):
        source = (ROOT / 'integrations/thinclient/rootfs/usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        joined = source.index("log('joined with the saved state')")
        self.assertIn('tpm_proof(name)', source[joined:joined + 300])


# ---------- the approval service's /renew ----------

def load_service():
    spec = importlib.util.spec_from_file_location('thinclient_approval_service_p366',
                                                  ROOT / 'integrations/headscale/thinclient_approval.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Renew(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 24, 6, 0, tzinfo=datetime.timezone.utc)

    def setUp(self):
        self.svc = load_service()
        self.config = {'prefix': 'tc', 'renew_per_day': 2, 'expiry_days': 30}
        self.node = {'id': '23', 'machineKey': 'mkey:' + MKEY + 'c5' * 16, 'name': NAME, 'tags': ['tag:thinclient'],
                     'expiry': '2027-01-10T06:00:00.123456789Z'}
        self.calls = []
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        self.counter = self.svc.Counter(str(folder / 'renewals.json'))

    def client(self, nodes):
        test = self

        class Client:
            def call(self, method, path, body=None, query=None):
                test.calls.append((method, path, query))
                return {'nodes': nodes} if path == 'node' else {}
        return Client()

    def renew(self, nodes, key=MKEY, name=NAME):
        return self.svc.renew(self.config, self.client(nodes), self.counter, key, name, self.NOW)

    def test_a_proven_thin_client_gets_its_expiry_moved_on(self):
        got = self.renew([self.node, dict(self.node, id='24', name='tc-ffffff', machineKey='mkey:' + 'ab' * 32)])
        self.assertEqual(got, {'ok': True, 'node_id': '23', 'name': NAME, 'until': '2027-01-23'})
        self.assertEqual(self.calls[-1], ('POST', 'node/23/expire', {'expiry': '2027-01-23T06:00:00Z'}))

    def test_refusals(self):
        for nodes, code in (([], 'unknown_node'), ([dict(self.node, tags=['tag:admin'])], 'not_a_thin_client'),
                            ([dict(self.node, expiry='2026-12-01T00:00:00Z')], 'node_expired')):
            with self.assertRaises(self.svc.Refused) as got:
                self.renew(nodes)
            self.assertEqual(got.exception.code, code)
        for name in ('laptop-1', NAME + '-d1'):     # a desk has no TPM, so nothing renews it
            with self.assertRaises(self.svc.Refused) as got:
                self.renew([dict(self.node, name=name)], name=name)
            self.assertEqual(got.exception.code, 'not_a_thin_client')

    def test_its_own_daily_limit(self):
        self.renew([self.node])
        self.renew([self.node])
        with self.assertRaises(self.svc.Refused) as got:
            self.renew([self.node])
        self.assertEqual(got.exception.code, 'daily_limit')

    def test_only_its_two_fields(self):
        self.assertEqual(self.svc.renew_fields(json.dumps({'machine_key': MKEY, 'name': NAME}).encode()), (MKEY, NAME))
        for body in ({'machine_key': MKEY}, {'machine_key': MKEY, 'name': NAME, 'tags': ['tag:admin']}):
            with self.assertRaises(self.svc.Refused):
                self.svc.renew_fields(json.dumps(body).encode())


# ---------- release_starts.py ----------

class ReleaseStarts(unittest.TestCase):
    """The release writes what its starts measure, in the form the ERP keeps (tpm_proof.released_entry)."""

    def test_a_release_folder_gives_the_measurements_the_start_log_shows(self):
        import io
        import tarfile
        import tcseal
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_thinclient_seal import pe
        spec = importlib.util.spec_from_file_location('release_starts', ROOT / 'integrations/thinclient/release_starts.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        folder = Path(tempfile.mkdtemp()) / '20261224-cd6037f'
        self.addCleanup(shutil.rmtree, folder.parent, True)
        folder.mkdir()
        (folder / 'vmlinuz').write_bytes(pe(b'kernel'))
        (folder / 'initrd.img').write_bytes(b'initrd' * 3)
        with tarfile.open(folder / 'boot.tar', 'w') as archive:
            for name, blob in (('EFI/BOOT/BOOTX64.EFI', pe(b'shim')), ('shimx64.efi', pe(b'shim')),
                               ('grubx64.efi', pe(b'sd-boot')), ('cmdline', CMDLINE.encode() + b'\n')):
                info = tarfile.TarInfo(name)
                info.size = len(blob)
                archive.addfile(info, io.BytesIO(blob))
        got = tool.starts(str(folder))
        self.assertEqual(got['kernel'], tcseal.authenticode(pe(b'kernel')).hex())
        self.assertEqual(got['loader'], tcseal.authenticode(pe(b'sd-boot')).hex())
        self.assertEqual(got['initrd'], hashlib.sha256(b'initrd' * 3).hexdigest())
        entry = P.released_entry(got)
        self.assertEqual(entry['cmdline'], P.base_cmdline(CMDLINE))
        self.assertNotIn('tc_slot', entry['cmdline'])
        with self.assertRaises(SystemExit):
            tool.starts(str(folder.parent))


# ---------- the whole proof on a software TPM (CI's Linux) ----------

def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@unittest.skipUnless(shutil.which('swtpm') and shutil.which('tpm2_createek'), 'needs swtpm and tpm2-tools (CI)')
class SoftwareTpm(unittest.TestCase):
    """tctpm's real tpm2-tools commands on swtpm: the server's credential opens, the quote verifies."""

    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        port = free_port()
        state = self.work / 'state'
        state.mkdir()
        self.ca = self.make_ek_certificate(state)
        self.swtpm = subprocess.Popen(['swtpm', 'socket', '--tpm2', '--tpmstate', f'dir={state}',
                                       '--server', f'type=tcp,port={port}', '--ctrl', f'type=tcp,port={port + 1}',
                                       '--flags', 'not-need-init,startup-clear'],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.swtpm.wait, 10)
        self.addCleanup(self.swtpm.terminate)
        time.sleep(1)
        env = {'TPM2TOOLS_TCTI': f'swtpm:host=127.0.0.1,port={port}'}
        patches = [mock.patch.dict(os.environ, env), mock.patch.object(tctpm, 'WORK', str(self.work / 'tpm')),
                   mock.patch.object(tctpm, 'TOOLS', os.path.dirname(shutil.which('tpm2_createek'))),
                   mock.patch.object(tctpm, 'available', return_value=True)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def make_ek_certificate(self, state):
        """swtpm_setup with swtpm's own test CA (swtpm_localca): the TPM gets an EK and its certificate in NV index
        0x01c00002, as a maker writes it. Returns the CA's folder (its root and intermediate), or None without
        swtpm_setup."""
        setup, localca = shutil.which('swtpm_setup'), shutil.which('swtpm_localca')
        if not (setup and localca):
            return None
        ca = self.work / 'ca'
        ca.mkdir()
        conf = self.work / 'swtpm_setup.conf'
        (self.work / 'swtpm-localca.conf').write_text(
            f'statedir = {ca}\nsigningkey = {ca}/signkey.pem\nissuercert = {ca}/issuercert.pem\n'
            f'certserial = {ca}/certserial\n', encoding='utf-8')
        (self.work / 'swtpm-localca.options').write_text(
            '--platform-manufacturer Unformat\n--platform-version 2.1\n--platform-model thinclient-test\n',
            encoding='utf-8')
        conf.write_text(f'create_certs_tool = {localca}\n'
                        f'create_certs_tool_config = {self.work}/swtpm-localca.conf\n'
                        f'create_certs_tool_options = {self.work}/swtpm-localca.options\n', encoding='utf-8')
        done = subprocess.run([setup, '--tpm2', '--tpmstate', str(state), '--createek', '--create-ek-cert',
                               '--config', str(conf), '--overwrite', '--pcr-banks', 'sha256'],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        return ca

    def test_the_makers_certificate_in_the_tpm_is_checked(self):
        # conditions (b) and (e): swtpm's test CA stands for a maker; with only our shipped makers it is pinned by key
        if self.ca is None:
            self.fail('swtpm_setup and swtpm_localca come with swtpm-tools (CI installs them)')
        from erpnext_drive_integrations.private_network import tpm_makers as M
        ek, _ = tctpm.keys()
        cert = tctpm.ek_certificate()
        self.assertTrue(cert, 'swtpm_setup wrote the EK certificate')
        store = M.Store()
        for pem in sorted(self.ca.glob('*.pem')):
            text = pem.read_bytes()
            if b'BEGIN CERTIFICATE' not in text:
                continue
            got = M.parse(text)
            store.add(got, 'swtpm test CA', got['subject'] == got['issuer'])
        self.assertTrue([c for c in store.certs if c['root']], [p.name for p in self.ca.iterdir()])
        ek_area = P.check_ek(ek)
        self.assertEqual(M.check(cert, ek_area, store=store, fetcher=None),
                         {'trust': 'maker', 'maker': 'swtpm test CA', 'why': 'maker_certificate'})
        self.assertEqual(M.check(cert, ek_area, fetcher=None)['trust'], 'key')

    def test_the_tools_and_the_server_agree(self):
        ek, ak = tctpm.keys()
        ek_area, ak_area = P.check_ek(ek), P.check_ak(ak)
        self.assertEqual(tctpm.code_letters(ek), P.tpm_code(ek_area))
        secret = os.urandom(32)
        id_object, seed = P.make_credential(ek_area, P.name(ak_area), secret)
        self.assertEqual(tctpm.activate(P.credential_file(id_object, seed)), secret)
        # the PCRs hold what the start log says: extend them with the log's events
        log = start_log(h('shim'), h('sdboot'), h('kernel'), P.cmdline_digest(CMDLINE), h('initrd'))
        for pcr, kind, digest, _ in P.parse_log(log):
            if pcr in P.QUOTED_PCRS and kind != P.EV_NO_ACTION:
                tctpm.tool('tpm2_pcrextend', f'{pcr}:sha256={digest.hex()}')
        challenge = {'secret_sha256': hashlib.sha256(secret).hexdigest(), 'ak': base64.b64encode(ak).decode(),
                     'ek_name': P.name(ek_area).hex(),
                     'code': CODE, 'machine_key': MKEY, 'name': NAME, 'at': time.time()}
        attest, signature = tctpm.quote(tctpm.nonce(secret, CODE, MKEY, NAME))
        got = P.verify(challenge, secret, attest, signature, log, CMDLINE, RELEASED)
        self.assertEqual(got['start']['initrd'], h('initrd').hex())
        with self.assertRaises(P.Refused) as refused:
            P.verify(dict(challenge, code='another-code'), secret, attest, signature, log, CMDLINE, RELEASED)
        self.assertEqual(refused.exception.code, 'quote_nonce')


if __name__ == '__main__':
    unittest.main()
