"""P234 (owner, 13 December 2026: "lets just keep this to admin only. is sending code necessary? can the admin see code
on his panel? user spells out over phone to confirm"): a waiting thin client tells the ERP it is waiting.

The approval page is as before (the typed code only). While it waits, the PC sends the ERP its code, its node name and
its machine key's public half once a minute, so the admin's page lists it; the admin approves after typing the last
six characters the person reads out. A weak PC keeps its node state in a root-only file under /run (memory), so the
machine key can be read; the screen never depends on the message.
"""
import base64
import importlib.machinery
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
HELPER = MODULE / 'rootfs/usr/local/sbin/thinclient-tailnet'
sys.dont_write_bytecode = True   # nothing compiled may land in the folder copied into the image
sys.path.insert(0, str(LIB))
import tcwaiting as t  # noqa: E402

PRIVATE = '77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'
PUBLIC = '8520f0098930a754748b7ddcb43ef75a'


def state(private_hex):
    return json.dumps({'_machinekey': base64.b64encode(f'privkey:{private_hex}'.encode()).decode()})


def load(conf, data, run, desk):
    os.environ.update(THINCLIENT_TAILNET_CONF=str(conf), THINCLIENT_DATA=str(data), THINCLIENT_RUN=str(run),
                      THINCLIENT_LIB=str(LIB), THINCLIENT_DESK_URL_FILE=str(desk))
    loader = importlib.machinery.SourceFileLoader('thinclient_tailnet_waiting', str(HELPER))
    spec = importlib.util.spec_from_loader('thinclient_tailnet_waiting', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class MachineKey(unittest.TestCase):
    def test_x25519_matches_rfc_7748(self):
        self.assertEqual(t.x25519_base(bytes.fromhex(PRIVATE)).hex(),
                         '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')
        bob = bytes.fromhex('5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb')
        self.assertEqual(t.x25519_base(bob).hex(),
                         'de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f')

    def test_only_the_public_half_leaves_the_state_file(self):
        folder = Path(tempfile.mkdtemp())
        path = folder / 'tailscaled.state'
        path.write_text(state(PRIVATE), encoding='utf-8')
        fp = t.machine_key_fingerprint(str(path))
        self.assertEqual(fp, PUBLIC)
        self.assertNotIn(PRIVATE[:16], fp)
        for bad in ('{}', 'not json', json.dumps({'_machinekey': 'bm9wZQ=='}),
                    json.dumps({'_machinekey': base64.b64encode(b'privkey:zz').decode()}), '[]'):
            path.write_text(bad, encoding='utf-8')
            self.assertEqual(t.machine_key_fingerprint(str(path)), '', bad)
        self.assertEqual(t.machine_key_fingerprint(str(folder / 'missing')), '')


class Message(unittest.TestCase):
    def test_the_address_comes_from_the_desk(self):
        self.assertEqual(t.announce_url('https://desk.example.com/app/home'),
                         'https://desk.example.com/api/method/erpnext_drive_integrations.private_network.waiting.announce')
        for bad in ('', 'http://desk.example.com/', 'desk.example.com', None):
            self.assertEqual(t.announce_url(bad), '', bad)

    def test_the_fields(self):
        self.assertEqual(t.announce_fields('LAzp nEyH xUd6 DONg', PUBLIC, 'tc-a1b2c3'),
                         {'code': 'LAzpnEyHxUd6DONg', 'machine_key': PUBLIC, 'name': 'tc-a1b2c3'})
        self.assertEqual(t.announce_fields('hskey-authreq-LAzpnEyHxUd6DONg', PUBLIC, 'tc-a1b2c3')['code'],
                         'LAzpnEyHxUd6DONg')
        for code, fp, name in (('', PUBLIC, 'tc-a'), ('LAzpnEyHxUd6DONg', '', 'tc-a'),
                               ('LAzpnEyHxUd6DONg', PUBLIC, ''), ('bad code!', PUBLIC, 'tc-a'),
                               ('LAzpnEyHxUd6DONg', PUBLIC, 'TC')):
            self.assertIsNone(t.announce_fields(code, fp, name))

    def test_sent_as_a_form_and_never_raises(self):
        sent = []

        def opener(request, timeout=None):
            sent.append((request.full_url, request.get_method(), urllib.parse.parse_qs(request.data.decode()),
                         timeout))
            return io.BytesIO(b'{}')
        self.assertTrue(t.announce('https://desk.example.com/', 'LAzpnEyHxUd6DONg', PUBLIC, 'tc-a1b2c3', opener))
        url, method, form, timeout = sent[0]
        self.assertTrue(url.endswith('/api/method/erpnext_drive_integrations.private_network.waiting.announce'))
        self.assertEqual((method, form, timeout), ('POST', {'code': ['LAzpnEyHxUd6DONg'], 'machine_key': [PUBLIC],
                                                            'name': ['tc-a1b2c3']}, 10))
        self.assertFalse(t.announce('https://desk.example.com/', 'LAzpnEyHxUd6DONg', PUBLIC, 'tc-a1b2c3',
                                    lambda *a, **k: 1 / 0))
        self.assertFalse(t.announce('', 'LAzpnEyHxUd6DONg', PUBLIC, 'tc-a1b2c3', opener))
        self.assertEqual(len(sent), 1, 'nothing is sent without a Desk')


class Daemon(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.conf = self.root / 'tailnet.json'
        self.data, self.run = self.root / 'data', self.root / 'run'
        self.data.mkdir()
        self.run.mkdir()
        self.conf.write_text(json.dumps({'login_server': 'https://vpn.example.com', 'hostname_prefix': 'tc'}),
                             encoding='utf-8')
        desk = self.root / 'desk-url'
        desk.write_text('https://desk.example.com/\n', encoding='utf-8')
        self.mod = load(self.conf, self.data, self.run, desk)

    def test_the_page_shows_the_typed_code_only(self):
        page = self.mod.approval_page('ABCD EFGH')
        self.assertIn("administrator's approval", page)
        self.assertIn('ABCD EFGH', page)
        self.assertNotIn('<svg', page)
        self.assertNotIn('QR', page.upper().replace('REQUIRE', ''))

    def test_a_waiting_pc_tells_the_erp_with_its_machine_key(self):
        self.mod.set_vault_status('weak')
        state_file = Path(self.mod.state_file())
        self.assertEqual(state_file, self.run / 'tailscale' / 'tailscaled.state')
        state_file.parent.mkdir()
        state_file.write_text(state(PRIVATE), encoding='utf-8')
        calls = []
        code = {'now': 'LAzp nEyH xUd6 DONg'}
        # P394: renew_key goes along as a keyword ('' here: no session key made in this test)
        with mock.patch.object(self.mod.tcwaiting, 'announce', side_effect=lambda *a, **kw: calls.append(a) or True):
            stop = self.mod.announcer(lambda: code['now'], 'tc-a1b2c3', every=3600)
            deadline = time.time() + 5
            while not calls and time.time() < deadline:
                time.sleep(0.05)
            code['now'] = 'Zzzz yyyy xxxx wwww'   # a new code is sent at once, not after the minute
            deadline = time.time() + 8
            while len(calls) < 2 and time.time() < deadline:
                time.sleep(0.05)
            stop.set()
        self.assertEqual(calls[0], ('https://desk.example.com/', 'LAzpnEyHxUd6DONg', PUBLIC, 'tc-a1b2c3'))
        self.assertEqual(calls[1][1], 'Zzzzyyyyxxxxwwww')
        self.assertEqual(len(calls), 2, 'the same code is not sent again within the minute')

    def test_a_failed_message_never_stops_the_wait(self):
        tries = []

        def broken(*args, **kw):   # P394: renew_key goes along as a keyword
            tries.append(args)
            raise RuntimeError('no network')
        code = {'now': 'ABCD EFGH IJKL'}
        with mock.patch.object(self.mod.tcwaiting, 'announce', side_effect=broken):
            stop = self.mod.announcer(lambda: code['now'], 'tc-a1b2c3', every=3600)
            deadline = time.time() + 5
            while not tries and time.time() < deadline:
                time.sleep(0.05)
            code['now'] = 'MNOP QRST UVWX'
            deadline = time.time() + 8
            while len(tries) < 2 and time.time() < deadline:
                time.sleep(0.05)
            stop.set()
        self.assertEqual(len(tries), 2, 'the thread goes on after a failure')

    def test_a_weak_pc_keeps_its_state_in_memory_as_a_file(self):
        # P227 kept a weak PC's node in memory (`mem:`); P234 keeps it in a root-only folder under /run, also memory,
        # so the machine key can be read. A stick's vault is used as before.
        self.mod.set_vault_status('weak')
        with mock.patch.object(self.mod.os, 'execv', side_effect=SystemExit) as execv:
            with self.assertRaises(SystemExit):
                self.mod.cmd_daemon()
        args = execv.call_args.args[1]
        self.assertIn(f'--state={self.run / "tailscale" / "tailscaled.state"}', args)
        self.assertNotIn('--state=mem:', args)
        self.assertFalse(any(a.startswith('--statedir') for a in args))
        if os.name == 'posix':
            self.assertEqual((self.run / 'tailscale').stat().st_mode & 0o777, 0o700)
        self.mod.set_vault_status('open')
        with mock.patch.object(self.mod, 'mounted', return_value=True), \
                mock.patch.object(self.mod.os, 'execv', side_effect=SystemExit) as execv:
            with self.assertRaises(SystemExit):
                self.mod.cmd_daemon()
        self.assertIn(f'--state={os.path.join(self.mod.VAULT, "tailscale", "tailscaled.state")}', execv.call_args.args[1])


if __name__ == '__main__':
    unittest.main()
