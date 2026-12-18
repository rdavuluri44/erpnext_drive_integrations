"""Bluetooth shared between the desks of one PC (P281; owner, 18 December 2026: one Wi-Fi + Bluetooth dongle per PC,
"password sign-in is not acceptable", "switch BT to the desk that requires login", back "after 2 minutes").

The image's own files are imported for real (tcbt, tchost, thinclient-host, thinclient-desk, thinclient-consent-host,
the extension's scripts under node); the controller, the desk's channel and /dev/vhci are socket pairs, the clock is
faked. The forwarding itself was tried on the build VM with a virtual controller and two Debian 13 desk VMs (guide
section 14). Written with AI assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tcbt  # noqa: E402
import tchost  # noqa: E402
import tcsettings  # noqa: E402

LINUX = sys.platform.startswith('linux')


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


EVT_RESET_DONE = bytes([tcbt.EVT, 0x0e, 0x04, 0x01, 0x03, 0x0c, 0x00])
CMD_READ_ADDR = bytes([tcbt.CMD, 0x09, 0x10, 0x00])
EVT_ADDR = bytes([tcbt.EVT, 0x0e, 0x0a, 0x01, 0x09, 0x10, 0x00, 1, 2, 3, 4, 5, 6])
ACL = bytes([tcbt.ACL, 0x01, 0x20, 0x03, 0x00, 0xaa, 0xbb, 0xcc])


class Framing(unittest.TestCase):
    def test_whole_packets_from_pieces(self):
        reader = tcbt.H4Reader()
        stream = CMD_READ_ADDR + EVT_ADDR + ACL
        got = []
        for i in range(len(stream)):
            got += reader.feed(stream[i:i + 1])
        self.assertEqual(got, [CMD_READ_ADDR, EVT_ADDR, ACL])
        iso = bytes([tcbt.ISO, 0x01, 0x00, 0x02, 0x40, 0x11, 0x22])   # the length's top bits are flags
        self.assertEqual(tcbt.H4Reader().feed(iso), [iso])

    def test_out_of_step_drops_what_is_buffered(self):
        reader = tcbt.H4Reader(tcbt.TO_CONTROLLER)
        self.assertEqual(reader.feed(EVT_ADDR), [])          # a desk never sends events to the controller
        self.assertEqual(reader.dropped, len(EVT_ADDR))
        self.assertEqual(reader.feed(CMD_READ_ADDR), [CMD_READ_ADDR])

    def test_reset_complete(self):
        self.assertTrue(tcbt.is_reset_complete(EVT_RESET_DONE))
        self.assertFalse(tcbt.is_reset_complete(EVT_ADDR))


@unittest.skipUnless(LINUX, "Linux only (sysfs names with colons)")
class Controllers(unittest.TestCase):
    def test_the_pcs_own_never_a_desks_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            devices = Path(tmp) / 'devices/pci0000:00/0000:00:14.0/usb1'
            for port, hci in (('1-4', 'hci0'), ('1-2.3', 'hci1')):
                (devices / port / f'{port}:1.0').mkdir(parents=True)
                (Path(tmp) / 'bt' / hci).mkdir(parents=True)
                os.symlink(devices / port / f'{port}:1.0', Path(tmp) / 'bt' / hci / 'device')
            (Path(tmp) / 'bt' / 'hci2').mkdir()                 # a virtual one (no device)
            found = tcbt.controllers(str(Path(tmp) / 'bt'))
        self.assertEqual([(c['name'], c['usb'], c['virtual']) for c in found],
                         [('hci0', '1-4', False), ('hci1', '1-2.3', False), ('hci2', '', True)])
        self.assertEqual(tcbt.shared_controller(found, ['1-2.3'])['name'], 'hci0')
        self.assertEqual(tcbt.shared_controller(found[1:2], ['1-2.3']), None)
        self.assertIsNone(tcbt.shared_controller([]))


class Rules(unittest.TestCase):
    def test_one_desk_at_a_time_and_back_after_the_hold(self):
        clock = Clock()
        broker = tcbt.Broker(120, clock)
        self.assertEqual(broker.want(1), tcbt.GRANTED)
        self.assertEqual(broker.want(2), tcbt.BUSY)
        self.assertEqual(broker.want(1), tcbt.GRANTED)          # asking again keeps it, the time is not renewed
        clock.now += 119
        self.assertIsNone(broker.expired())
        clock.now += 1
        self.assertEqual(broker.expired(), 1)                   # owner: "after 2 minutes"
        self.assertEqual(broker.want(2), tcbt.GRANTED)
        self.assertFalse(broker.done(1))
        self.assertTrue(broker.done(2))
        self.assertEqual(broker.want(1, available=False), tcbt.UNAVAILABLE)
        self.assertIsNone(broker.holder)

    def test_texts_are_the_agreed_ones(self):
        self.assertEqual(tcbt.TEXT_BUSY, 'Phone sign-in is in use on another desk. It will be free in a moment.')
        self.assertEqual(tcbt.TEXT_UNAVAILABLE,
                         'Phone sign-in is not available on this PC right now. Ask your administrator.')
        script = (EXTENSION / 'bluetooth.js').read_text(encoding='utf-8')
        self.assertIn(json.dumps(tcbt.TEXT_BUSY)[1:-1], script)
        self.assertIn(json.dumps(tcbt.TEXT_UNAVAILABLE)[1:-1], script)

    def test_setting(self):
        self.assertEqual(tcsettings.DEFAULTS['host']['bluetooth_hold_seconds'], tcbt.HOLD_SECONDS)
        self.assertEqual(tcbt.HOLD_SECONDS, 120)
        self.assertEqual(tcsettings.LIMITS['host.bluetooth_hold_seconds'], (30, 600))
        base = dict(tcsettings.DEFAULTS['host'])
        self.assertFalse(tcsettings.host_errors(dict(base, bluetooth_hold_seconds=30)))
        self.assertTrue(tcsettings.host_errors(dict(base, bluetooth_hold_seconds=29)))
        self.assertTrue(tcsettings.host_errors(dict(base, bluetooth_hold_seconds=True)))
        self.assertEqual(tchost.checked_settings({'bluetooth_hold_seconds': 300})['bluetooth_hold_seconds'], 300)


class DeskChannel(unittest.TestCase):
    def test_messages(self):
        self.assertEqual(tchost.parse_agent_line('{"bluetooth": "want"}', 1), ('bluetooth', 'want'))
        self.assertEqual(tchost.parse_agent_line('{"bluetooth": "done"}', 1), ('bluetooth', 'done'))
        self.assertIsNone(tchost.parse_agent_line('{"bluetooth": "granted"}', 1))   # only the host says that

    def test_qemu_has_the_bluetooth_channel(self):
        ids = {'uuid': 'u', 'system_serial': 's', 'board_serial': 'b', 'disk_serial': 'd', 'mac': '02:00:00:00:00:01'}
        kw = dict(mem_mb=2048, cpus=2, slot_device='/dev/sda3', kernel='k', initrd='i', line='l', disk='d', ids=ids,
                  gl=False, agent='/run/a', qmp='/run/q', audio=False)
        cmd = tchost.qemu_command(1, bt='/run/thinclient/host/desk1.bt', **kw)
        self.assertIn('socket,id=bt,path=/run/thinclient/host/desk1.bt,server=on,wait=off', cmd)
        self.assertIn('virtserialport,chardev=bt,name=in.unformat.bt', cmd)
        self.assertNotIn('virtserialport,chardev=bt,name=in.unformat.bt', tchost.qemu_command(1, **kw))
        self.assertEqual(tchost.BT_PORT, tcbt.PORT)


@unittest.skipUnless(LINUX, 'Linux only (sequenced-packet sockets stand in for the controller and /dev/vhci)')
class Forwarding(unittest.TestCase):
    """The host's Share and the desk's DeskRelay, joined as on a PC: controller <-> Share <-> channel <-> DeskRelay
    <-> the desk's /dev/vhci."""

    def setUp(self):
        self.ctl_host, self.ctl_chip = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.desks = {}
        self.lines = []

        def connect(desk):
            ours, theirs = socket.socketpair()
            self.desks[desk] = theirs
            return ours

        self.share = tcbt.Share(lambda: self.ctl_host, connect, self.lines.append)
        self.share.start()
        self.addCleanup(self.share.close)

    def wait(self, cond, seconds=3.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if cond():
                return True
            time.sleep(0.02)
        return False

    def chip_answers_reset(self):
        self.ctl_chip.settimeout(3)
        self.assertEqual(self.ctl_chip.recv(100), tcbt.HCI_RESET)
        self.ctl_chip.send(EVT_RESET_DONE)

    def test_packets_go_to_the_holder_only_and_reset_between_desks(self):
        self.assertTrue(self.share.ensure_controller())
        self.ctl_chip.send(EVT_ADDR)                              # nobody holds it: dropped
        self.assertTrue(self.wait(lambda: self.share.stats['dropped'] == 1))
        self.share.give(1)
        self.assertTrue(self.wait(lambda: 1 in self.desks and self.share.desk == 1))
        desk = self.desks[1]
        desk.sendall(CMD_READ_ADDR[:2])                           # split across reads
        desk.sendall(CMD_READ_ADDR[2:] + ACL)
        self.ctl_chip.settimeout(3)
        self.assertEqual(self.ctl_chip.recv(100), CMD_READ_ADDR)
        self.assertEqual(self.ctl_chip.recv(100), ACL)
        self.ctl_chip.send(EVT_ADDR)
        desk.settimeout(3)
        self.assertEqual(desk.recv(100), EVT_ADDR)
        self.share.give(2)                                        # to desk 2: desk 1 is cut, the controller reset
        self.chip_answers_reset()
        self.assertTrue(self.wait(lambda: self.share.desk == 2))
        self.assertEqual(desk.recv(100), b'')
        self.assertEqual(self.share.stats['resets'], 1)
        self.desks[2].close()                                     # desk 2 restarted: free again
        self.chip_answers_reset()
        self.assertTrue(self.wait(lambda: self.share.desk is None and self.share.want_desk is None))

    def test_desk_relay_makes_a_controller_while_connected(self):
        port_desk, port_host = socket.socketpair()
        vhci_kernel, vhci_relay = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        relay = tcbt.DeskRelay('/nonexistent', log=self.lines.append)

        def open_vhci():   # the real one writes "make a controller" to /dev/vhci and reads its number
            relay.index = 0
            return vhci_relay.detach()

        relay.open_vhci = open_vhci
        done = threading.Event()

        def session():
            try:
                relay.session(port_desk.fileno())
            finally:
                done.set()

        threading.Thread(target=session, daemon=True).start()
        vhci_kernel.send(bytes([tcbt.VENDOR, 0x00]))   # the kernel's reply to "make a controller": dropped later
        vhci_kernel.send(CMD_READ_ADDR)                # the desk's Bluetooth service asks the controller
        port_host.settimeout(3)
        self.assertEqual(port_host.recv(100), CMD_READ_ADDR)   # the vendor packet never reaches the host
        port_host.sendall(EVT_ADDR + ACL)
        self.assertEqual(vhci_kernel.recv(100), EVT_ADDR)      # one packet per write, as /dev/vhci takes them
        self.assertEqual(vhci_kernel.recv(100), ACL)
        port_host.close()                                      # the host takes it back
        self.assertTrue(done.wait(3))
        self.assertIsNone(relay.index)


class DeskSide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.desk = load('thinclient_desk_bt', RFS / 'usr/local/sbin/thinclient-desk')

    def make(self, local):
        clock, sent = Clock(), []
        bt = self.desk.Bluetooth(lambda k, v: sent.append((k, v)), lambda: local, clock)
        return bt, clock, sent

    def test_granted_then_ready_once_the_controller_is_on(self):
        local = []
        bt, clock, sent = self.make(local)
        self.assertEqual(bt.ask('want'), 'wait')
        self.assertEqual(sent, [('bluetooth', 'want')])
        bt.from_host('granted')
        self.assertEqual(bt.ask('want'), 'wait')
        local.append({'index': 0, 'virtual': True, 'up': True})
        self.assertEqual(bt.ask('want'), 'ready')
        self.assertEqual(bt.ask('done'), 'done')
        self.assertEqual(sent[-1], ('bluetooth', 'done'))

    def test_busy_asks_again_by_itself(self):
        bt, clock, sent = self.make([])
        bt.ask('want')
        bt.from_host('busy')
        self.assertEqual(bt.ask('want'), 'busy')
        self.assertEqual(len(sent), 1)                 # not again within BT_ASK_AGAIN
        clock.now += self.desk.BT_ASK_AGAIN
        self.assertEqual(bt.ask('want'), 'busy')
        self.assertEqual(len(sent), 2)
        bt.from_host('granted')
        self.assertEqual(bt.ask('want'), 'wait')

    def test_unavailable(self):
        bt, clock, sent = self.make([])
        bt.ask('want')
        bt.from_host('unavailable')
        self.assertEqual(bt.ask('want'), 'unavailable')
        bt2, clock2, _ = self.make([])
        bt2.ask('want')
        clock2.now += self.desk.BT_WAIT_MAX + 1
        self.assertEqual(bt2.ask('want'), 'unavailable')      # the host never answered
        bt3, clock3, _ = self.make([])
        bt3.ask('want')
        bt3.from_host('granted')
        clock3.now += self.desk.BT_WAIT_MAX + 1
        self.assertEqual(bt3.ask('want'), 'unavailable')      # lent, but the desk's controller never came up

    def test_a_desks_own_adapter_needs_no_host(self):
        bt, _, sent = self.make([{'index': 0, 'virtual': False, 'up': True}])
        self.assertEqual(bt.ask('want'), 'ready')
        self.assertEqual(sent, [])

    def test_host_answers(self):
        self.assertEqual(self.desk.host_answer(b'{"bluetooth": "busy"}'), 'busy')
        self.assertIsNone(self.desk.host_answer(b'{"bluetooth": "want"}'))
        self.assertIsNone(self.desk.host_answer(b'nonsense'))

    def test_unit(self):
        text = (UNITS / 'thinclient-desk-bt.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=tc_desk', text)
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-desk bt', text)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-desk-bt.service', customize)


@unittest.skipUnless(LINUX, 'Linux only (thinclient-host imports pwd)')
class HostSide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host_mod = load('thinclient_host_bt', RFS / 'usr/local/sbin/thinclient-host')

    def make(self, available=True):
        host = object.__new__(self.host_mod.Host)
        clock = Clock()
        host.bt = tcbt.Broker(120, clock)
        events = []

        class FakeShare:
            want_desk = None
            error = '' if available else 'no controller'
            ctl = object() if available else None
            stats = {'to_desk': 0, 'to_controller': 0, 'resets': 0}

            def ensure_controller(self):
                return available

            def give(self, desk):
                self.want_desk = desk
                events.append(('give', desk))

            def take_back(self):
                self.want_desk = None
                events.append(('back',))

        host.bt_share = FakeShare()
        host.agents = {}
        host.want = {1: 'run', 2: 'run'}
        told = []
        host.tell = lambda desk, kind, value: told.append((desk, value))
        return host, clock, events, told

    def test_want_busy_done_and_hold(self):
        host, clock, events, told = self.make()
        host.bt_ask(1, 'want')
        host.bt_ask(2, 'want')
        self.assertEqual(told, [(1, 'granted'), (2, 'busy')])
        host.bt_ask(1, 'done')
        host.bt_ask(2, 'want')
        self.assertEqual(told[-1], (2, 'granted'))
        clock.now += 120
        host.bt_round()
        self.assertEqual(events, [('give', 1), ('back',), ('give', 2), ('back',)])
        self.assertIsNone(host.bt.holder)

    def test_a_desk_that_stops_gives_it_back(self):
        host, clock, events, told = self.make()
        host.bt_ask(1, 'want')
        host.want[1] = 'asleep'
        host.bt_round()
        self.assertIsNone(host.bt.holder)
        self.assertEqual(events[-1], ('back',))

    def test_no_controller(self):
        host, _, events, told = self.make(available=False)
        host.bt_ask(1, 'want')
        self.assertEqual(told, [(1, 'unavailable')])
        self.assertEqual(events, [])
        self.assertEqual(host.bt_text(), 'no controller')


class BrowserHelper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helper = load('thinclient_consent_host_bt', RFS / 'usr/local/sbin/thinclient-consent-host')

    def test_not_a_desk(self):
        self.assertEqual(self.helper.bluetooth_answer({'ask': 'want'}, '/nonexistent/desk-bt.sock'),
                         {'type': 'bluetooth', 'state': 'none'})
        self.assertEqual(self.helper.bluetooth_answer({'ask': 'steal'}), {'type': 'bluetooth', 'state': 'none'})

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX') and LINUX, 'Unix sockets')
    def test_the_desks_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'desk-bt.sock')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)
            got = []

            def serve():
                conn, _ = server.accept()
                got.append(conn.recv(100))
                conn.sendall(b'{"bluetooth": "busy"}\n')
                conn.close()

            threading.Thread(target=serve, daemon=True).start()
            self.assertEqual(self.helper.bluetooth_answer({'ask': 'want'}, path), {'type': 'bluetooth', 'state': 'busy'})
            self.assertEqual(json.loads(got[0]), {'bluetooth': 'want'})
            server.close()


PAGE = r"""
const fs = require('fs'); const vm = require('vm');
const [mainScript, contentScript, answers] = process.argv.slice(1);
const queue = JSON.parse(answers);
const listeners = [], asked = [], calls = [];
const body = {children: [], append(...c) { this.children.push(...c); }};
function el(tag) { const e = {tag, children: [], style: {}, textContent: '', className: '', setAttribute() {},
  append(...c) { e.children.push(...c); }, remove() { body.children = body.children.filter((x) => x !== e); },
  attachShadow() { const r = el('#shadow'); e.shadow = r; return r; }}; return e; }
const document = {body, documentElement: body, createElement: el};
const window = {addEventListener: (t, f) => listeners.push(f), removeEventListener: (t, f) => {
    const i = listeners.indexOf(f); if (i >= 0) listeners.splice(i, 1); },
  postMessage: (data) => setImmediate(() => listeners.slice().forEach((f) => f({source: window, data})))};
const navigator = {credentials: {get: (o) => { calls.push(o.mediation || 'modal'); return Promise.resolve('cred'); }}};
const chrome = {runtime: {lastError: undefined, sendMessage: (m, cb) => { asked.push(m.ask);
  const state = m.ask === 'done' ? 'done' : (queue.shift() || 'ready'); setImmediate(() => cb({type: 'bluetooth', state})); }}};
const text = () => { const find = (n) => { if (n.tag === 'style') return ''; if (n.textContent) return n.textContent;
  for (const c of (n.children || []).concat(n.shadow ? [n.shadow] : [])) { const f = find(c); if (f) return f; } return ''; };
  return find(body); };
const shown = [];
const ctx = {window, document, navigator, chrome, location: {origin: 'https://sign-in.example.com'},
  setTimeout: (f, ms) => setTimeout(f, Math.min(ms, 5)), clearTimeout, Promise, Date, JSON};
ctx.setTimeout = (f, ms) => setTimeout(() => { shown.push(text()); f(); }, Math.min(ms, 5));
vm.runInNewContext(fs.readFileSync(contentScript, 'utf-8'), ctx);
vm.runInNewContext(fs.readFileSync(mainScript, 'utf-8'), ctx);
(async () => {
  await navigator.credentials.get({publicKey: {}, mediation: 'conditional'});
  const r = await navigator.credentials.get({publicKey: {}});
  const during = text();
  await new Promise((res) => setTimeout(res, 20));
  process.stdout.write(JSON.stringify({r, asked, calls, shown, during, after: text()}));
})();
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Page(unittest.TestCase):
    def run_page(self, answers):
        done = subprocess.run(['node', '-e', PAGE, str(EXTENSION / 'bluetooth-main.js'),
                               str(EXTENSION / 'bluetooth.js'), json.dumps(answers)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_busy_then_free(self):
        out = self.run_page(['busy', 'busy', 'wait', 'ready'])
        self.assertEqual(out['r'], 'cred')
        self.assertEqual(out['calls'], ['conditional', 'modal'])       # passkey suggestions never borrow it
        self.assertEqual(out['asked'], ['want', 'want', 'want', 'want', 'done'])
        self.assertIn(tcbt.TEXT_BUSY, out['shown'])
        self.assertEqual(out['after'], '')                              # gone once the sign-in ended

    def test_not_available_still_opens_the_prompt(self):
        out = self.run_page(['unavailable'])
        self.assertEqual(out['calls'], ['conditional', 'modal'])
        self.assertEqual(out['during'], tcbt.TEXT_UNAVAILABLE)
        self.assertEqual(out['asked'], ['want', 'done'])

    def test_not_a_desk(self):
        out = self.run_page(['none'])
        self.assertEqual(out['during'], '')
        self.assertEqual(out['asked'], ['want', 'done'])

    def test_manifest(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        main = [s for s in manifest['content_scripts'] if 'bluetooth-main.js' in s['js']]
        own = [s for s in manifest['content_scripts'] if 'bluetooth.js' in s['js']]
        self.assertEqual(main[0].get('world'), 'MAIN')
        self.assertEqual(main[0]['run_at'], 'document_start')
        self.assertNotIn('world', own[0])
        self.assertEqual(own[0]['run_at'], 'document_start')


class Documented(unittest.TestCase):
    def test_documented(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        decisions = (ROOT / 'docs/decisions.md').read_text(encoding='utf-8')
        self.assertIn('`host.bluetooth_hold_seconds`', readme)
        for text in (tcbt.TEXT_BUSY, tcbt.TEXT_UNAVAILABLE, 'host.bluetooth_hold_seconds', 'tcbt.py',
                     'thinclient-desk-bt.service'):
            self.assertIn(text, guide)
        self.assertIn('Bluetooth shared between the desks', decisions)


if __name__ == '__main__':
    unittest.main()
