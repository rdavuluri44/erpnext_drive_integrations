"""P394 (owner, 25 December 2026: "the ERP gives a thin client session only to a TC that proves itself; without a chip
the approved private-network key counts"): the thin client's side of CONTRACT.md section 14, with the contract's own
test values.

  - tcproof: the site, the six signed lines, the session key with the image's openssl, and the helper's checks
    (bad-request, not-this-session, no-key);
  - tctpm: `session_key` goes with the TPM challenge, and the quote covers it only when the ERP says it takes it;
  - tcwaiting: `renew_key` in every waiting message, with or without the TPM's six;
  - thinclient-profile-ctl and thinclient-web-helper: the "proof" request and the sessions' device (the node's name);
  - tcdesks and thinclient-tailnet: a desk is always named after its PC and never joins under a name of its own; the
    key is kept by the TPM's proof or by the approval.
"""
import base64
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
RFS = ROOT / 'integrations/thinclient/rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import tcdesks  # noqa: E402
import tcproof  # noqa: E402
import tctpm  # noqa: E402
import tcwaiting  # noqa: E402
from erpnext_drive_integrations.private_network import tpm_proof as P  # noqa: E402

OPENSSL = shutil.which('openssl')
# CONTRACT.md section 14, "Test values" (final at c8464c0c5)
RAW = b'\x07' * 32
SITE, CHALLENGE, SID, DEVICE, PROFILE = 'https://erp.example.com', 'c' * 64, 'a' * 32, 'thinclient-a1b2c3', 'work'
KEY = 'ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c'
SIGNATURE = ('e48820a02e4a4502da3f3055a935b399db3cd51dcf647cf2120baac9c43a3718'
             'a5878ee90b0e9f47d7c0d283768eb83e2269ebd808545ba1791b30be126f980a')
WAS = 'thinclient-0d0d0d'
SIGNATURE_WAS = ('fb2f6f71c46ef2e60f7b86837c4a413479eab03f66264b579d808ecb94aa79ff'
                 '752f10508b0a958249d20a73914c46f50fc70242a2df283a65111b89151f3805')
START_ID = 'd' * 32
KEY_SIGNATURE = ('88a1b864f41f83a2d8878709fbea77f301848cfc20afbadba482cc8253ddafff'
                 '9c433dc7798417c566d1e7a1ac570e424f2abe26dae853af230d22c745fcd909')
QUOTE_DATA = '029b724ec348d3eb51eec214ec02ca7c0e2dee8d30583d32bfca3f7741b8bf1d'
SECRET, CODE, MKEY = b'\x73' * 32, 'LAzpnEyHxUd6DONgAbCdEfGh', 'ab' * 16


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Folder(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        if OPENSSL:
            patch = mock.patch.object(tcproof, 'OPENSSL', OPENSSL)
            patch.start()
            self.addCleanup(patch.stop)

    def key_file(self):
        path = self.dir / 'key.pem'
        path.write_bytes(tcproof.pem_from_raw(RAW))
        return str(path)


class Bytes(unittest.TestCase):
    def test_the_site_comes_from_the_images_address_in_lower_case(self):
        self.assertEqual(tcproof.site('https://ERP.Example.com/app/home'), 'https://erp.example.com')
        self.assertEqual(tcproof.site('https://erp.example.com:8443/'), 'https://erp.example.com:8443')
        for bad in ('', 'http://erp.example.com', 'https://user:pw@erp.example.com', 'erp.example.com', 'https://'):
            self.assertEqual(tcproof.site(bad), '', bad)

    def test_seven_lines_the_last_was(self):
        self.assertEqual(tcproof.session_text(SITE, CHALLENGE, SID, DEVICE, PROFILE),
                         f'tc-session-v2\n{SITE}\n{CHALLENGE}\n{SID}\n{DEVICE}\n{PROFILE}\n'.encode())
        self.assertEqual(tcproof.session_text(SITE, CHALLENGE, SID, DEVICE, PROFILE, WAS),
                         f'tc-session-v2\n{SITE}\n{CHALLENGE}\n{SID}\n{DEVICE}\n{PROFILE}\n{WAS}'.encode())

    def test_the_start_text_six_lines_none_at_the_end(self):
        self.assertEqual(tcproof.start_text(SITE, START_ID, MKEY, DEVICE, KEY),
                         f'tc-start-v1\n{SITE}\n{START_ID}\n{MKEY}\n{DEVICE}\n{KEY}'.encode())

    def test_the_quote_covers_the_session_key(self):
        self.assertEqual(tctpm.nonce(SECRET, CODE, MKEY, DEVICE, KEY).hex(), QUOTE_DATA)
        # without it (an older ERP): exactly the server's bytes of today
        self.assertEqual(tctpm.nonce(SECRET, CODE, MKEY, DEVICE), P.nonce(SECRET, CODE, MKEY, DEVICE))


@unittest.skipUnless(OPENSSL, 'openssl (the image has it; CI has it)')
class Key(Folder):
    def test_the_contracts_key_and_signature(self):
        key = self.key_file()
        self.assertEqual(tcproof.public_key(key), KEY)
        self.assertEqual(tcproof.sign(key, tcproof.session_text(SITE, CHALLENGE, SID, DEVICE, PROFILE)), SIGNATURE)
        self.assertEqual(tcproof.sign(key, tcproof.session_text(SITE, CHALLENGE, SID, DEVICE, PROFILE, WAS)),
                         SIGNATURE_WAS)

    def test_the_contracts_key_signature(self):
        state = str(self.dir / 'session-key.json')
        tcproof.write_state(self.key_file(), KEY, '', state)   # counted or not: the proof is what makes it count
        self.assertEqual(tcproof.start_signature('https://ERP.example.com/app', START_ID, MKEY, DEVICE, KEY, state),
                         KEY_SIGNATURE)
        self.assertEqual(tcproof.start_signature(SITE, START_ID, MKEY, DEVICE, 'e' * 64, state), '')   # another key
        self.assertEqual(tcproof.start_signature(SITE, '', MKEY, DEVICE, KEY, state), '')

    def test_a_new_key_is_root_only_and_verifies(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        path = str(self.dir / 'sub' / 'session-key.pem')
        public, made = tcproof.ensure_key(path)
        self.assertTrue(made)
        self.assertEqual(tcproof.ensure_key(path), (public, False))
        if os.name == 'posix':
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        data = b'tc-session-v2\nx'
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(tcproof.sign(path, data)), data)


class SignedInMemory(unittest.TestCase):
    """P422: the message openssl signs (for `typed` the window's secret, the two characters and F) stays in memory:
    a memfd, else a file in RUN; never beside the key (without a TPM beside the node's saved state)."""

    def sign(self, memfd_works=True, memfd=True):
        seen = []

        def fake(args, data=None, pass_fds=()):
            where = args[args.index('-in') + 1]
            if where.startswith('/proc/self/fd/'):
                if not memfd_works:
                    raise OSError('openssl exit 1: no size')
                fd = int(where.rsplit('/', 1)[1])
                self.assertEqual(tuple(pass_fds), (fd,))
                seen.append(('memfd', os.pread(fd, 1000, 0)))
            else:
                with open(where, 'rb') as handle:
                    seen.append((os.path.dirname(where), handle.read()))
            return b's' * 64
        with tempfile.TemporaryDirectory() as keys, tempfile.TemporaryDirectory() as run:
            with mock.patch.object(tcproof, '_openssl', fake), mock.patch.object(tcproof, 'RUN', run):
                if not memfd:
                    with mock.patch.object(tcproof, '_sign_in_memory', lambda path, data: None):
                        got = tcproof.sign(os.path.join(keys, 'session-key.pem'), b'tc-typed-v1\nx')
                else:
                    got = tcproof.sign(os.path.join(keys, 'session-key.pem'), b'tc-typed-v1\nx')
            self.assertEqual(got, (b's' * 64).hex())
            self.assertEqual(os.listdir(keys), [])       # nothing was ever written beside the key
            self.assertEqual(os.listdir(run), [])        # nor left in RUN
            return seen, run

    @unittest.skipUnless(hasattr(os, 'memfd_create'), 'Linux only (memfd)')
    def test_a_memfd_first(self):
        seen, _run = self.sign()
        self.assertEqual(seen, [('memfd', b'tc-typed-v1\nx')])

    @unittest.skipUnless(hasattr(os, 'memfd_create'), 'Linux only (memfd)')
    def test_an_openssl_that_cannot_read_the_memfd_uses_run(self):
        seen, run = self.sign(memfd_works=False)
        self.assertEqual(seen, [(run, b'tc-typed-v1\nx')])

    def test_without_a_memfd_a_file_in_run(self):
        seen, run = self.sign(memfd=False)
        self.assertEqual(seen, [(run, b'tc-typed-v1\nx')])

    def test_no_file_beside_the_key_in_the_source(self):
        source = (LIB / 'tcproof.py').read_text(encoding='utf-8')
        part = source[source.index('def _sign_in_memory('):source.index('# ---------- this start')]
        self.assertNotIn('dirname(path)', part)         # the message's place never comes from the key's
        self.assertIn('_sign_in_memory(path, data)', part[part.index('def sign('):])


@unittest.skipUnless(OPENSSL, 'openssl (the image has it; CI has it)')
class HelperChecks(Folder):
    def setUp(self):
        super().setUp()
        self.state = str(self.dir / 'session-key.json')
        tcproof.write_state(self.key_file(), KEY, 'tpm', self.state)

    def ask(self, own=DEVICE, next_id=SID, desk='https://erp.example.com/app', was='', **change):
        args = dict({'challenge': CHALLENGE, 'session_id': SID, 'device': DEVICE, 'profile': PROFILE}, **change)
        return tcproof.proof(args, own, next_id, desk, self.state, was=was)

    def refused(self, code, **kw):
        with self.assertRaises(tcproof.Refused) as got:
            self.ask(**kw)
        self.assertEqual(got.exception.code, code)
        return got.exception.status

    def test_it_signs_its_own_next_session(self):
        self.assertEqual(self.ask(), {'key': KEY, 'signature': SIGNATURE})
        self.assertEqual(self.ask(was=WAS), {'key': KEY, 'signature': SIGNATURE_WAS})
        # a `was` in the request is not read: only the helper's own counts
        args = {'challenge': CHALLENGE, 'session_id': SID, 'device': DEVICE, 'profile': PROFILE, 'was': WAS}
        self.assertEqual(tcproof.proof(args, DEVICE, SID, SITE, self.state), {'key': KEY, 'signature': SIGNATURE})

    def test_bad_request(self):
        for change in ({'challenge': 'C' * 64}, {'challenge': 'c' * 63}, {'session_id': 'x'}, {'device': 'A-1'},
                       {'profile': 'admin'}, {'challenge': None}):
            self.assertEqual(self.refused('bad-request', **change), 400)
        with self.assertRaises(tcproof.Refused):
            tcproof.proof(['not', 'an', 'object'], DEVICE, SID, SITE, self.state)

    def test_not_this_session(self):
        self.assertEqual(self.refused('not-this-session', next_id='b' * 32), 409)
        self.refused('not-this-session', device='thinclient-ffffff')
        self.refused('not-this-session', own='')

    def test_no_key(self):
        tcproof.write_state(self.key_file(), KEY, '', self.state)    # made, not kept by the ERP yet
        self.assertEqual(self.refused('no-key'), 409)
        tcproof.accept('approval', KEY, self.state)
        self.assertEqual(self.ask()['key'], KEY)
        os.unlink(self.state)
        self.refused('no-key')
        tcproof.write_state(self.key_file(), KEY, 'tpm', self.state)
        self.refused('no-key', desk='http://erp.example.com')       # no site, no signature

    def test_the_approval_is_kept_beside_the_key(self):
        key = self.key_file()
        tcproof.write_state(key, KEY, '', self.state)
        self.assertEqual(tcproof.approved_public(key), '')
        tcproof.accept('approval', KEY, self.state)
        self.assertEqual(tcproof.approved_public(key), KEY)
        tcproof.accept('tpm', 'f' * 64, self.state)                 # another key: nothing changes
        self.assertEqual(tcproof.read_state(self.state)['accepted'], 'approval')


class Announce(unittest.TestCase):
    def test_renew_key_in_every_message_with_or_without_the_tpm(self):
        fp = 'f' * 32
        name = 'thinclient-a1b2c3'
        plain = tcwaiting.announce_fields(CODE, fp, name, renew_key=KEY)
        self.assertEqual(plain['renew_key'], KEY)
        self.assertNotIn('tpm', plain)
        both = tcwaiting.announce_fields(CODE, fp, name, tpm='ABCDEF', renew_key=KEY)
        self.assertEqual((both['tpm'], both['renew_key']), ('ABCDEF', KEY))
        for bad in ('', KEY.upper(), KEY[:-1]):
            self.assertNotIn('renew_key', tcwaiting.announce_fields(CODE, fp, name, renew_key=bad))


class TpmChallenge(unittest.TestCase):
    """tctpm.prove: session_key goes with the challenge; the quote covers it only when the ERP says it takes it."""

    def setUp(self):
        from test_thinclient_tpm_proof import CMDLINE, Fixture
        self.f = Fixture(code='')
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        (self.work / 'log').write_bytes(self.f.log)
        (self.work / 'cmdline').write_text(CMDLINE + '\n', encoding='utf-8')
        for name, value in (('WORK', str(self.work / 'tpm')), ('EVENT_LOG', str(self.work / 'log')),
                            ('CMDLINE', str(self.work / 'cmdline'))):
            patch = mock.patch.object(tctpm, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        f = self.f

        def quote(extra):
            self.extra = extra
            events = P.parse_log(f.log)
            return f.tpm.quote(extra, {p: P.replay(events, p) for p in P.QUOTED_PCRS})
        for patch in (mock.patch.object(tctpm, 'available', return_value=True),
                      mock.patch.multiple(tctpm, keys=lambda: (f.tpm.tpm2b(f.tpm.ek), f.tpm.tpm2b(f.tpm.ak)),
                                          activate=f.tpm.activate, quote=quote,
                                          ek_certificate=mock.Mock(return_value=b''),
                                          facts=mock.Mock(return_value={}))):
            patch.start()
            self.addCleanup(patch.stop)

    def run_prove(self, takes, result='renewed', key=KEY, signer=None):
        from test_thinclient_tpm_proof import Answer
        sent = []

        def opener(request, timeout=None):
            fields = dict(__import__('urllib.parse').parse.parse_qsl(request.data.decode()))
            sent.append(fields)
            if request.full_url.endswith('.challenge'):
                ek_area, ak_area = P.check_ek(base64.b64decode(fields['ek'])), P.check_ak(base64.b64decode(fields['ak']))
                id_object, seed = P.make_credential(ek_area, P.name(ak_area), self.f.secret)
                body = {'ok': True, 'id': 'c' * 32,
                        'credential': base64.b64encode(P.credential_file(id_object, seed)).decode()}
                if takes:
                    body['session_key'] = True
                return Answer({'message': body})
            return Answer({'message': {'ok': True, 'result': result, 'tpm': P.tpm_code(self.f.ek_area)}})
        got = tctpm.prove('https://desk.example.com', DEVICE, MKEY, '', opener=opener, log=lambda text: None,
                          session_key=key, key_signer=signer)
        return got, sent

    def test_a_newer_erp_takes_the_key_and_the_quote_covers_it(self):
        got, sent = self.run_prove(True)
        self.assertEqual(sent[0]['session_key'], KEY)
        self.assertEqual(self.extra, tctpm.nonce(self.f.secret, '', MKEY, DEVICE, KEY))
        self.assertTrue(got['kept'])
        self.assertFalse(self.run_prove(True, result='recorded')[0]['kept'])   # a first "recorded" keeps no key

    def test_an_older_erp_gets_todays_bytes(self):
        got, _ = self.run_prove(False)
        self.assertEqual(self.extra, P.nonce(self.f.secret, '', MKEY, DEVICE))
        self.assertFalse(got['kept'])

    def test_a_malformed_key_is_not_sent(self):
        got, sent = self.run_prove(True, key='XYZ', signer=lambda cid: KEY_SIGNATURE)
        self.assertNotIn('session_key', sent[0])
        self.assertNotIn('key_signature', sent[1])
        self.assertFalse(got['kept'])

    def test_key_signature_whenever_the_key_was_sent(self):
        ids = []

        def signer(cid):
            ids.append(cid)
            return KEY_SIGNATURE
        for takes, result in ((True, 'failed'), (False, 'renewed')):
            ids.clear()
            _, sent = self.run_prove(takes, result=result, signer=signer)
            self.assertEqual(ids, ['c' * 32])                     # the id the challenge answered
            self.assertEqual(sent[1]['key_signature'], KEY_SIGNATURE)
        # none to give, or a broken one: left out, the proof goes on
        for broken in (lambda cid: '', lambda cid: 'XYZ', mock.Mock(side_effect=OSError('openssl'))):
            got, sent = self.run_prove(True, signer=broken)
            self.assertNotIn('key_signature', sent[1])
            self.assertTrue(got['kept'])


class DeskNames(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        for name, value in (('PCNAME_FILE', str(self.dir / 'desk-pcname.json')),
                            ('PCNAME_WANTED', str(self.dir / 'desk-pcname-wanted'))):
            patch = mock.patch.object(tcdesks, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_an_answer_without_a_name_is_asked_again(self):
        Path(tcdesks.PCNAME_FILE).write_text('{}\n', encoding='utf-8')
        self.assertEqual(tcdesks.pc_name_for_desk(2, wait=0), '')
        self.assertFalse(os.path.exists(tcdesks.PCNAME_FILE))
        Path(tcdesks.PCNAME_FILE).write_text(json.dumps({'name': 'thinclient-71d070'}), encoding='utf-8')
        self.assertEqual(tcdesks.pc_name_for_desk(2, wait=0), 'thinclient-71d070-d2')
        self.assertEqual(tcdesks.kept_desk_name(2), 'thinclient-71d070-d2')

    def test_the_sessions_device_is_the_node_name(self):
        Path(tcdesks.PCNAME_FILE).write_text(json.dumps({'name': 'thinclient-71d070'}), encoding='utf-8')
        self.assertEqual(tcproof.node_device('boot=live tc_desk=2 tc_desks=2'), 'thinclient-71d070-d2')
        with mock.patch.object(tcdesks, 'pc_name', return_value='thinclient-abcdef'):
            self.assertEqual(tcproof.node_device('boot=live'), 'thinclient-abcdef')
        os.unlink(tcdesks.PCNAME_FILE)
        self.assertEqual(tcproof.node_device('boot=live tc_desk=2 tc_desks=2'), '')   # never its own card's name


class ProfileCtl(unittest.TestCase):
    def setUp(self):
        self.ctl_mod = load('thinclient_profile_ctl_p394', RFS / 'usr/local/sbin/thinclient-profile-ctl')
        sessions = mock.Mock(open={}, queue=[])
        sessions.current.return_value = (None, None)
        self.ctl = self.ctl_mod.Ctl(mock.Mock(), mock.Mock(), sessions, post=lambda e: ('ok', {}),
                                    offer=lambda: {'personal': False, 'until': None}, zone='Asia/Kolkata',
                                    offer_sign=str(Path(tempfile.mkdtemp()) / 'x.js'))

    def test_the_device_is_the_node_name_and_proof_is_passed_on(self):
        with mock.patch.object(tcproof, 'node_device', return_value=DEVICE):
            self.assertEqual(self.ctl.status()['device'], DEVICE)
            with mock.patch.object(tcproof, 'proof', return_value={'key': KEY, 'signature': SIGNATURE}) as proof, \
                    mock.patch.object(self.ctl, '_desk_url', return_value='https://erp.example.com/app'):
                got = self.ctl.dispatch(1000, {'verb': 'proof', 'args': {'challenge': CHALLENGE}})
            was = self.ctl.was()    # while the node's name is patched: without it, it is this computer's own
        self.assertEqual(got, {'key': KEY, 'signature': SIGNATURE})
        self.assertEqual(proof.call_args[0][1:], (DEVICE, self.ctl.next_id, 'https://erp.example.com/app'))
        self.assertEqual(proof.call_args[1], {'was': was})   # the helper's own `was`, as in /session/status

    def test_a_refusal_keeps_its_code_and_status(self):
        with mock.patch.object(tcproof, 'node_device', return_value=DEVICE):
            with self.assertRaises(self.ctl_mod.CtlError) as got:
                self.ctl.dispatch(1000, {'verb': 'proof', 'args': {'challenge': CHALLENGE, 'session_id': 'b' * 32,
                                                                    'device': DEVICE, 'profile': 'work'}})
        self.assertEqual((got.exception.code, got.exception.status), ('not-this-session', 409))

    def test_was_is_the_old_card_name_when_it_differs(self):
        with mock.patch.object(tcproof, 'node_device', return_value=DEVICE), \
                mock.patch.object(self.ctl_mod.tcsession, 'device_name', return_value='thinclient-0a0b0c'):
            self.assertEqual(self.ctl.status()['was'], 'thinclient-0a0b0c')
        with mock.patch.object(tcproof, 'node_device', return_value=DEVICE), \
                mock.patch.object(self.ctl_mod.tcsession, 'device_name', return_value=DEVICE):
            self.assertEqual(self.ctl.status()['was'], '')

    def test_a_new_code_once_per_start_only_while_nobody_is_signed_in(self):
        run = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, run, True)
        (run / 'tailnet-ip').write_text('100.64.0.9\n', encoding='utf-8')
        state = str(run / 'session-key.json')
        tcproof.write_state(str(run / 'k.pem'), KEY, '', state)
        with mock.patch.multiple(tcproof, STATE=state, JOINED=str(run / 'tailnet-ip'),
                                 NEW_CODE_ASKED=str(run / 'new-code-asked')), \
                mock.patch.object(self.ctl, 'hosting', return_value=False):
            self.ctl.desk_seen = True                       # someone is signed in: wait
            self.assertFalse(self.ctl.new_code('on'))
            self.ctl.desk_seen = False
            self.assertFalse(self.ctl.new_code('off'))      # the switch is off (or "watch", reported as off)
            self.assertTrue(self.ctl.new_code('on'))
            self.assertFalse(self.ctl.new_code('on'))       # once per start
        self.ctl.system.start_later.assert_called_once_with('thinclient-tailnet-new-code.service')

    def test_proof_refused_for_its_own_next_session_only(self):
        with mock.patch.object(tcproof, 'refused_by_erp') as refused:
            self.assertEqual(self.ctl.dispatch(1000, {'verb': 'proof-refused',
                                                      'args': {'session_id': self.ctl.next_id}}), {})
            refused.assert_called_once_with()
            for sid, code in (('b' * 32, 'not-this-session'), ('x', 'bad-request'), (None, 'bad-request')):
                with self.assertRaises(self.ctl_mod.CtlError) as got:
                    self.ctl.dispatch(1000, {'verb': 'proof-refused', 'args': {'session_id': sid}})
                self.assertEqual(got.exception.code, code)
        self.assertEqual(refused.call_count, 1)


class DeskAnnounce(unittest.TestCase):
    """A desk's waiting message: its own name, its own key, never a TPM's six (CONTRACT.md section 14)."""

    def test_a_desk_sends_renew_key_and_no_tpm(self):
        import threading
        from test_thinclient_tpm_proof import load_tailnet
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        mod = load_tailnet(root)
        sent, done = [], threading.Event()

        def announce(desk, code, fingerprint, name, **kw):
            sent.append((name, kw))
            done.set()
            return True
        for desk, want_tpm in ((2, None), (0, 'ABCDEF')):
            sent.clear()
            done.clear()
            with mock.patch.object(mod.tcdesks, 'desk_number', return_value=desk), \
                    mock.patch.object(mod.tcwaiting, 'announce', side_effect=announce), \
                    mock.patch.object(mod.tcwaiting, 'machine_key_fingerprint', return_value='f' * 32), \
                    mock.patch.object(mod, 'session_public', return_value=KEY), \
                    mock.patch.object(mod, 'desk_url', return_value='https://erp.example.com/'):
                stop = mod.announcer(lambda: CODE, 'thinclient-71d070-d2', get_tpm=lambda: 'ABCDEF')
                self.assertTrue(done.wait(10))
                stop.set()
            name, kw = sent[0]
            self.assertEqual(name, 'thinclient-71d070-d2')
            self.assertEqual(kw['renew_key'], KEY)
            self.assertEqual(kw.get('tpm'), want_tpm)


class Switch(unittest.TestCase):
    def test_was_and_the_switch_in_offer(self):
        import io
        import tcsession
        urls = []

        def opener(message):
            def answer(request, timeout=None):
                urls.append(request.full_url)
                return io.BytesIO(json.dumps({'message': message}).encode())
            return answer
        got = tcsession.get_offer('https://erp.example.com', DEVICE, 'Asia/Kolkata', was='thinclient-0a0b0c',
                                  opener=opener({'personal': False, 'ticket_proof': 'on'}))
        self.assertIn('was=thinclient-0a0b0c', urls[-1])
        self.assertEqual(got['ticket_proof'], 'on')
        for message, want in (({'ticket_proof': 'watch'}, 'off'), ({}, 'off'), ({'ticket_proof': 'off'}, 'off')):
            self.assertEqual(tcsession.get_offer('https://erp.example.com', DEVICE, 'UTC', was=DEVICE,
                                                 opener=opener(message))['ticket_proof'], want)
            self.assertNotIn('was=', urls[-1])                # the same name: not sent


class Counted(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.state = str(self.dir / 'session-key.json')
        self.key = str(self.dir / 'k.pem')
        tcproof.write_state(self.key, KEY, '', self.state)
        self.now = [100.0]

    def clock(self):
        self.now[0] += 1
        return self.now[0]

    def test_an_approval_before_the_first_failed_proof_does_not_count(self):
        tcproof.accept('approval', KEY, self.state, self.clock)
        tcproof.note_failed(KEY, self.state, self.clock)
        self.assertFalse(tcproof.counted(tcproof.read_state(self.state)))

    def test_an_approval_after_it_stays_when_a_later_try_fails_again(self):
        tcproof.note_failed(KEY, self.state, self.clock)
        tcproof.accept('approval', KEY, self.state, self.clock)
        tcproof.note_failed(KEY, self.state, self.clock)       # the 12-hourly retry fails again
        self.assertTrue(tcproof.counted(tcproof.read_state(self.state)))

    def test_a_good_proof_counts(self):
        tcproof.note_failed(KEY, self.state, self.clock)
        tcproof.accept('tpm', KEY, self.state, self.clock)
        self.assertTrue(tcproof.counted(tcproof.read_state(self.state)))

    def test_after_the_erps_refusal_the_key_does_not_count_until_taken_again(self):
        tcproof.accept('tpm', KEY, self.state, self.clock)
        tcproof.refused_by_erp(None, self.state, self.clock)
        st = tcproof.read_state(self.state)
        self.assertFalse(tcproof.counted(st))
        self.assertTrue(tcproof.needs_new_code('on', False, False, st, joined=True, asked=False))
        tcproof.note_failed(KEY, self.state, self.clock)       # a later failed try keeps the refusal
        self.assertFalse(tcproof.counted(tcproof.read_state(self.state)))
        tcproof.accept('approval', KEY, self.state, self.clock)   # the new code's approval
        self.assertTrue(tcproof.counted(tcproof.read_state(self.state)))

    def test_when_a_new_code_is_asked(self):
        st = tcproof.read_state(self.state)
        self.assertTrue(tcproof.needs_new_code('on', False, False, st, joined=True, asked=False))
        for args in (('off', False, False), ('on', True, False), ('on', False, True)):
            self.assertFalse(tcproof.needs_new_code(*args, st, joined=True, asked=False), args)
        self.assertFalse(tcproof.needs_new_code('on', False, False, st, joined=False, asked=False))
        self.assertFalse(tcproof.needs_new_code('on', False, False, st, joined=True, asked=True))
        self.assertFalse(tcproof.needs_new_code('on', False, False, {}, joined=True, asked=False))   # no key at all
        tcproof.accept('tpm', KEY, self.state)
        self.assertFalse(tcproof.needs_new_code('on', False, False, tcproof.read_state(self.state), joined=True,
                                                asked=False))


class Sources(unittest.TestCase):
    """What a fake cannot show in the scripts: the order of the steps and the files the image gets."""

    def read(self, rel):
        return (RFS / rel).read_text(encoding='utf-8')

    def test_the_helper_passes_proof_on_with_its_usual_checks(self):
        source = self.read('usr/local/sbin/thinclient-web-helper')
        at = source.index("if path == '/session/proof':")
        post = source.index('def do_POST')
        self.assertLess(source.index('self._check()', post), at)   # origin, host, kiosk user and token first
        self.assertIn("self.profile.call('proof', args)", source[at:at + 400])
        refused = source.index("if path == '/session/proof-refused':")
        self.assertLess(source.index('self._check()', post), refused)
        self.assertIn("self._json(200, {'ok': True})", source[refused:refused + 300])

    def test_a_desk_never_joins_under_a_name_of_its_own(self):
        source = self.read('usr/local/sbin/thinclient-tailnet')
        up = source.index('def cmd_up')
        body = source[up:source.index('\ndef ', up + 10)]
        self.assertNotIn("(tcdesks.pc_name_for_desk(desk) if desk else '') or hostname", body)
        self.assertIn('return 1', body[body.index('name = tcdesks.pc_name_for_desk(desk)'):][:300])
        # the PC's name is known to its desks before the vault and the join
        self.assertLess(body.index('keep_node_name(name)'), body.index('vault_status()'))

    def test_the_approval_and_the_proof_keep_the_key(self):
        source = self.read('usr/local/sbin/thinclient-tailnet')
        self.assertIn('approved_with_key(desk, name, public)', source)
        self.assertIn("tcproof.accept('tpm', public)", source)
        self.assertIn('renew_key=session_public()', source)

    def test_the_timer_proves_again_twice_a_day_and_is_enabled(self):
        timer = self.read('etc/systemd/system/thinclient-tpm-reprove.timer')
        self.assertIn('OnUnitActiveSec=12h', timer)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-tailnet prove',
                      self.read('etc/systemd/system/thinclient-tpm-reprove.service'))
        customize = (ROOT / 'integrations/thinclient/customize.sh').read_text(encoding='utf-8')
        self.assertIn('thinclient-tpm-reprove.timer', customize)


if __name__ == '__main__':
    unittest.main()
