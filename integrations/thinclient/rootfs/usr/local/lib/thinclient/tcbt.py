"""Bluetooth shared between the desks of one PC (P281; owner, 18 December 2026: one network connection per PC, such
as one Wi-Fi + Bluetooth USB dongle; "password sign-in is not acceptable"; only one Bluetooth adapter per PC; "we
need to find a way to switch BT to the desk that requires login").

How it works. The PC's one Bluetooth controller stays with the PC (its Wi-Fi with it). The host takes the controller
from its own Bluetooth service (the kernel's HCI user channel: nothing on the PC uses it meanwhile; the Wi-Fi of a
combo dongle is another interface and driver, and keeps working). Each desk VM has a second channel to the host
(virtio-serial port in.unformat.bt). When a desk's sign-in page asks for the phone, the desk asks the host over its
desk channel ({"bluetooth": "want"}); when no other desk holds the controller, the host connects the controller to that
desk's Bluetooth channel and forwards the controller's packets both ways (HCI in the H4 framing, as on a serial
Bluetooth chip). Inside the desk, thinclient-desk bt turns the channel into a Bluetooth controller of its own
(/dev/vhci, the kernel's virtual HCI driver): the desk's Bluetooth service, and Chromium's phone sign-in with it, use it
as they would a built-in adapter. The desk gives it back when the sign-in finishes ({"bluetooth": "done"}), and the
host takes it back anyway after host.bluetooth_hold_seconds (2 minutes by default). Between two desks the host resets
the controller (HCI_Reset), so nothing of one desk's connections reaches the next.

P422 (owner, 1 January 2027: signing in on a computer with a code from the phone): while no desk has borrowed the
controller and a desk asked for phones' numbers, the host listens itself (listen(True); the scanner is tcphone's
HostScan: passive LE scanning, and the numbers in the reports). Before a desk borrows it, a listening host resets it
first, so the desk gets it as after any other desk; while a desk has it, the host hears nothing.

The agreed texts (owner, 18 December 2026), shown on the desk's sign-in page only, nothing else:
  Bluetooth free: nothing new;
  another desk signing in now: TEXT_BUSY, and the page tries again by itself;
  Bluetooth not working on this PC: TEXT_UNAVAILABLE.

Used by thinclient-host (Share, Broker), thinclient-desk (DeskRelay) and the consent extension's helper. Written with
AI assistance (Claude Code).
"""
import ctypes
import errno
import os
import select
import socket
import struct
import threading
import time

TEXT_BUSY = 'Phone sign-in is in use on another desk. It will be free in a moment.'
TEXT_UNAVAILABLE = 'Phone sign-in is not available on this PC right now. Ask your administrator.'

HOLD_SECONDS = 120            # the default of host.bluetooth_hold_seconds (owner: "after 2 minutes")
PORT = 'in.unformat.bt'       # the desk's Bluetooth channel (/dev/virtio-ports/in.unformat.bt inside the desk)
SYS_BT = os.environ.get('THINCLIENT_SYS_BT', '/sys/class/bluetooth')
VHCI = os.environ.get('THINCLIENT_VHCI', '/dev/vhci')
RESET_WAIT = 2.0              # seconds the host waits for the controller's answer to HCI_Reset between desks

# HCI packet types (H4) and their header sizes: (header length, offset of the length field, its size in bytes)
CMD, ACL, SCO, EVT, ISO, VENDOR = 0x01, 0x02, 0x03, 0x04, 0x05, 0xff
HEADERS = {CMD: (3, 2, 1), ACL: (4, 2, 2), SCO: (3, 2, 1), EVT: (2, 1, 1), ISO: (4, 2, 2)}
TO_CONTROLLER = (CMD, ACL, SCO, ISO)      # what a desk may send to the controller
FROM_CONTROLLER = (EVT, ACL, SCO, ISO)    # what the controller sends to the desk
MAX_PACKET = 4 + 0xffff

HCI_RESET = bytes([CMD, 0x03, 0x0c, 0x00])
EVT_CMD_COMPLETE = 0x0e

AF_BLUETOOTH, BTPROTO_HCI = 31, 1
HCI_CHANNEL_USER = 1
HCIDEVDOWN = 0x400448CA        # _IOW('H', 202, int)
HCIGETDEVINFO = 0x800448D3     # _IOR('H', 211, int)
HCI_UP = 0


# ---------- H4 framing ----------

class H4Reader:
    """Splits a byte stream into whole HCI packets (type byte first). A byte that cannot start a packet means the
    stream is out of step: everything buffered is dropped (counted in .dropped), as a serial chip's driver would."""

    def __init__(self, allowed=None):
        self.buf = bytearray()
        self.allowed = tuple(allowed) if allowed else tuple(HEADERS)
        self.dropped = 0

    def feed(self, data):
        self.buf += data
        out = []
        while self.buf:
            kind = self.buf[0]
            if kind not in self.allowed:
                self.dropped += len(self.buf)
                self.buf.clear()
                break
            head, at, size = HEADERS[kind]
            if len(self.buf) < 1 + head:
                break
            length = int.from_bytes(self.buf[1 + at:1 + at + size], 'little')
            if kind == ISO:
                length &= 0x3fff
            total = 1 + head + length
            if len(self.buf) < total:
                break
            out.append(bytes(self.buf[:total]))
            del self.buf[:total]
        return out


def is_reset_complete(packet):
    """The controller's Command Complete for HCI_Reset."""
    return len(packet) >= 6 and packet[0] == EVT and packet[1] == EVT_CMD_COMPLETE and packet[4:6] == b'\x03\x0c'


# ---------- the PC's controller ----------

def controllers(sys_bt=SYS_BT):
    """The Bluetooth controllers the kernel has: [{'index': 0, 'name': 'hci0', 'usb': '1-2' or '', 'virtual'}]."""
    out = []
    try:
        names = sorted(os.listdir(sys_bt))
    except OSError:
        return out
    for name in names:
        if not (name.startswith('hci') and name[3:].isdigit()):
            continue
        device = os.path.join(sys_bt, name, 'device')
        real = os.path.realpath(device) if os.path.exists(device) else ''
        usb = ''
        for part in real.split('/'):
            if part and part[0].isdigit() and '-' in part and ':' not in part:
                usb = part
        out.append({'index': int(name[3:]), 'name': name, 'usb': usb, 'virtual': not real})
    return out


def shared_controller(found, passed_ports=()):
    """The controller the host shares between its desks: the PC's own (built in, or the Wi-Fi + Bluetooth dongle),
    never one passed whole to a desk (a Bluetooth-only USB adapter on a desk's seat: passed_ports). The lowest index
    when there are several (owner: one Bluetooth adapter per PC). None when there is none."""
    usable = [c for c in found if c['usb'] not in passed_ports or not c['usb']]
    return min(usable, key=lambda c: c['index']) if usable else None


def _libc():
    return ctypes.CDLL(None, use_errno=True)


class _SockaddrHci(ctypes.Structure):
    _fields_ = [('family', ctypes.c_ushort), ('dev', ctypes.c_ushort), ('channel', ctypes.c_ushort)]


def open_user_channel(index, tries=5):
    """The controller hciN on the HCI user channel: the PC's own Bluetooth service lets go of it and every packet
    goes through this socket only. The controller is switched off first (HCIDEVDOWN; the PC's Bluetooth service may
    have switched it on); the kernel refuses the user channel while it is on (EALREADY/EBUSY), so this tries again."""
    import fcntl
    libc = _libc()
    last = None
    for _ in range(tries):
        ctl = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
        try:
            try:
                fcntl.ioctl(ctl.fileno(), HCIDEVDOWN, index)
            except OSError as exc:
                if exc.errno not in (errno.EALREADY, errno.ENODEV):
                    last = exc
        finally:
            ctl.close()
        sock = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
        addr = _SockaddrHci(AF_BLUETOOTH, index, HCI_CHANNEL_USER)
        if libc.bind(sock.fileno(), ctypes.byref(addr), ctypes.sizeof(addr)) == 0:
            return sock
        code = ctypes.get_errno()
        sock.close()
        last = OSError(code, os.strerror(code))
        if code not in (errno.EALREADY, errno.EBUSY):
            break
        time.sleep(0.3)
    raise last or OSError(errno.ENODEV, 'no controller')


def controller_up(index):
    """True when hciN is switched on (inside a desk: its Bluetooth service has taken the controller up)."""
    import fcntl
    sock = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
    try:
        buf = bytearray(92)
        struct.pack_into('<H', buf, 0, index)
        fcntl.ioctl(sock.fileno(), HCIGETDEVINFO, buf, True)
        flags = struct.unpack_from('<I', buf, 16)[0]
        return bool(flags >> HCI_UP & 1)
    except OSError:
        return False
    finally:
        sock.close()


# ---------- who holds the controller (the host) ----------

GRANTED, BUSY, UNAVAILABLE = 'granted', 'busy', 'unavailable'
WAIT_FRESH = 10.0     # a desk turned away keeps its place in the queue while it asked again within this (it asks every 2-3 s)
COOLDOWN = 30.0       # a desk whose hold ran out lets every desk that asked meanwhile go first, for this long


class Broker:
    """One desk at a time. want(desk) gives the controller to that desk when no other desk holds it (or the holder's
    time ran out), else BUSY; UNAVAILABLE when the PC has no controller it can share. done(desk) and the hold time
    (hold_seconds, from the grant) give it back. Pure rules, no sockets (the tests drive it with their own clock).
    Fairness (P310 review, 20 December 2026): the desks turned away wait in the order they were first turned away, and
    the controller goes to the first of them that asks again; a desk whose hold ran out (a page that kept it the whole
    time) gives way to every desk that asked within COOLDOWN, so a page asking again and again cannot keep the others
    out."""

    def __init__(self, hold_seconds=HOLD_SECONDS, clock=time.monotonic):
        self.hold_seconds = hold_seconds
        self.clock = clock
        self.holder = None
        self.since = 0.0
        self.waiting = {}       # desk turned away -> [first turned away, last asked]; first come, first served
        self.cooling = {}       # desk whose hold ran out -> until when it gives way

    def expired(self):
        """The holder whose time ran out (then nobody holds it), or None."""
        if self.holder is not None and self.clock() - self.since >= self.hold_seconds:
            gone, self.holder = self.holder, None
            self.cooling[gone] = self.clock() + COOLDOWN
            return gone
        return None

    def _first_waiting(self, desk, now):
        """The desk that should get it next, other than desk, or None."""
        fresh = COOLDOWN if self.cooling.get(desk, 0) > now else WAIT_FRESH
        others = [(t[0], d) for d, t in self.waiting.items() if d != desk and now - t[1] < fresh]
        mine = self.waiting.get(desk)
        ahead = [d for first, d in sorted(others) if mine is None or first < mine[0]]
        return ahead[0] if ahead else None

    def want(self, desk, available=True):
        self.expired()
        if not available:
            return UNAVAILABLE
        now = self.clock()
        self.waiting = {d: t for d, t in self.waiting.items() if now - t[1] < COOLDOWN}
        self.cooling = {d: t for d, t in self.cooling.items() if t > now}
        if self.holder == desk:
            return GRANTED
        if self.holder is None and self._first_waiting(desk, now) is None:
            self.since = now
            self.holder = desk
            self.waiting.pop(desk, None)
            return GRANTED
        self.waiting.setdefault(desk, [now, now])[1] = now
        return BUSY

    def done(self, desk):
        if self.holder == desk:
            self.holder = None
            return True
        return False


class Share:
    """The host's side: the PC's controller on the HCI user channel, forwarded to the desk that holds it (connect_desk:
    a function giving a connected stream socket to desk N's Bluetooth channel, QEMU's chardev). One thread; give() and
    take_back() may be called from any thread. Packets the controller sends while no desk holds it are dropped, unless
    the host listens for phones (P422: listen(), scanner)."""

    def __init__(self, open_controller, connect_desk, log=print, scanner=None):
        self.open_controller = open_controller
        self.connect_desk = connect_desk
        self.log = log
        self.lock = threading.Lock()
        self.ctl = None
        self.desk = None          # the desk connected now
        self.desk_sock = None
        self.want_desk = None     # the desk that should be connected (set by give/take_back)
        self.desk_reader = None
        self.wake_r, self.wake_w = os.pipe()
        self.stats = {'to_desk': 0, 'to_controller': 0, 'dropped': 0, 'resets': 0}
        self.error = ''
        self.scanner = scanner    # P422: tcphone.HostScan, or None
        self.want_listen = False  # P422: a desk asked for phones' numbers
        self.scanning = False     # P422: the host's own passive scan is on
        self.scan_failed = False  # P422: the controller took neither form of the scan commands (said once)
        self.stop = False
        self.thread = None

    # -- called by the host --
    def ensure_controller(self):
        """Open the controller once; False (with .error) when the PC has none or it cannot be taken."""
        with self.lock:
            if self.ctl is not None:
                return True
            try:
                self.ctl = self.open_controller()
            except OSError as exc:
                self.error = f'the PC\'s Bluetooth controller could not be taken: {exc}'
                return False
            self.error = ''
        self._kick()
        return True

    def give(self, desk):
        with self.lock:
            self.want_desk = desk
        self._kick()

    def take_back(self):
        with self.lock:
            self.want_desk = None
        self._kick()

    def listen(self, on):
        """P422: listen for phones while no desk holds the controller (on), or not."""
        with self.lock:
            changed = self.want_listen != bool(on)
            self.want_listen = bool(on)
        if changed:
            self._kick()

    def start(self):
        self.thread = threading.Thread(target=self.run, name='bluetooth-share', daemon=True)
        self.thread.start()

    def close(self):
        self.stop = True
        self._kick()

    def _kick(self):
        try:
            os.write(self.wake_w, b'.')
        except OSError:
            pass

    # -- the thread --
    def _switch(self):
        with self.lock:
            want = self.want_desk
        if want == self.desk and (want is None or self.desk_sock is not None):
            return
        if self.desk_sock is not None:
            self.desk_sock.close()
            self.desk_sock = None
            self.log(f'Bluetooth: taken back from desk {self.desk}')
            self.desk = None
            self._reset()
        if want is not None and self.ctl is not None:
            if self.scanning:
                # P422: the host was listening; the desk gets the controller reset, as after another desk
                self.scanning = False
                self._reset()
                self.log('Bluetooth: no longer listening for phones (a desk borrows it)')
            try:
                self.desk_sock = self.connect_desk(want)
            except OSError as exc:
                self.log(f'Bluetooth: desk {want} could not be connected: {exc}')
                with self.lock:
                    if self.want_desk == want:
                        self.want_desk = None
                return
            self.desk = want
            self.desk_reader = H4Reader(TO_CONTROLLER)
            self.log(f'Bluetooth: given to desk {want}')

    def _listen_switch(self):
        """P422: the host's own scan on while a desk asked for numbers and no desk holds or is given the controller;
        off otherwise."""
        with self.lock:
            should = (self.want_listen and self.scanner is not None and self.ctl is not None and self.desk_sock is None
                      and self.want_desk is None)
        if should and not self.scanning and not self.scan_failed:
            self._reset()
            for extended in (True, False):
                if all(self._command(packet, opcode) == 0 for packet, opcode in self.scanner.commands(extended)):
                    self.scanning = True
                    self.log('Bluetooth: listening for phones' + (' (extended scan)' if extended else ''))
                    return
                self._reset()
            self.scan_failed = True
            self.log('Bluetooth: the controller did not take the scan commands; not listening for phones')
        elif not should and self.scanning and self.desk_sock is None:
            self.scanning = False
            self._reset()
            self.log('Bluetooth: no longer listening for phones')

    def _command(self, packet, opcode):
        """P422: one command to the controller; its status, or None without an answer in time. Other packets meanwhile
        are dropped."""
        try:
            self.ctl.send(packet)
            deadline = time.monotonic() + RESET_WAIT
            while time.monotonic() < deadline:
                ready, _, _ = select.select([self.ctl], [], [], max(0.0, deadline - time.monotonic()))
                if not ready:
                    break
                status = self.scanner.status(self.ctl.recv(MAX_PACKET), opcode)
                if status is not None:
                    return status
        except OSError as exc:
            self.log(f'Bluetooth: a scan command failed: {exc}')
        return None

    def _reset(self):
        """HCI_Reset between two desks; the controller's other packets meanwhile are dropped."""
        if self.ctl is None:
            return
        try:
            self.ctl.send(HCI_RESET)
            deadline = time.monotonic() + RESET_WAIT
            while time.monotonic() < deadline:
                ready, _, _ = select.select([self.ctl], [], [], max(0.0, deadline - time.monotonic()))
                if not ready:
                    break
                packet = self.ctl.recv(MAX_PACKET)
                if is_reset_complete(packet):
                    self.stats['resets'] += 1
                    return
            self.log('Bluetooth: the controller did not answer the reset in time')
        except OSError as exc:
            self.log(f'Bluetooth: reset failed: {exc}')

    def _controller_lost(self, exc):
        self.log(f'Bluetooth: the controller went away: {exc}')
        with self.lock:
            if self.ctl is not None:
                self.ctl.close()
            self.ctl = None
            self.error = f'the PC\'s Bluetooth controller went away: {exc}'
            self.want_desk = None
            self.scanning, self.scan_failed = False, False
        if self.desk_sock is not None:
            self.desk_sock.close()
        self.desk_sock, self.desk = None, None

    def run(self):
        while not self.stop:
            self._switch()
            self._listen_switch()
            fds = [self.wake_r]
            if self.ctl is not None:
                fds.append(self.ctl)
            if self.desk_sock is not None:
                fds.append(self.desk_sock)
            try:
                ready, _, _ = select.select(fds, [], [], 1.0)
            except (OSError, ValueError):
                time.sleep(0.2)
                continue
            if self.wake_r in ready:
                os.read(self.wake_r, 4096)
            if self.ctl is not None and self.ctl in ready:
                try:
                    packet = self.ctl.recv(MAX_PACKET)
                except OSError as exc:
                    self._controller_lost(exc)
                    continue
                if not packet:
                    self._controller_lost(OSError(errno.ENODEV, 'closed'))
                    continue
                if self.desk_sock is not None and packet[0] in FROM_CONTROLLER:
                    try:
                        self.desk_sock.sendall(packet)
                        self.stats['to_desk'] += 1
                    except OSError:
                        self._desk_gone()
                elif self.scanning and self.desk_sock is None:
                    self.scanner.packet(packet)       # P422: numbers go to the desks that asked, never to a log
                else:
                    self.stats['dropped'] += 1
            if self.desk_sock is not None and self.desk_sock in ready:
                try:
                    data = self.desk_sock.recv(65536)
                except OSError:
                    data = b''
                if not data:
                    self._desk_gone()
                    continue
                for packet in self.desk_reader.feed(data):
                    try:
                        self.ctl.send(packet)
                        self.stats['to_controller'] += 1
                    except OSError as exc:
                        self._controller_lost(exc)
                        break

    def _desk_gone(self):
        """The desk's channel closed (the desk stopped or restarted): the controller is free again."""
        self.log(f'Bluetooth: desk {self.desk} closed its channel')
        if self.desk_sock is not None:
            self.desk_sock.close()
        self.desk_sock = None
        with self.lock:
            if self.want_desk == self.desk:
                self.want_desk = None
        self.desk = None
        self._reset()


# ---------- inside a desk ----------

class DeskRelay:
    """The desk's side: while the host connects the desk's Bluetooth channel (port), the desk has a Bluetooth controller
    of its own (/dev/vhci); when the host takes it back, the controller goes away. port_path: the virtio-serial port
    (or, in tests, any path a stream can be opened on)."""

    def __init__(self, port_path, vhci=VHCI, log=print):
        self.port_path = port_path
        self.vhci_path = vhci
        self.log = log
        self.index = None          # the desk's controller (hciN) while it has one

    def wait_connected(self, fd):
        """Block until the host has opened its end of the port (virtio-serial says POLLHUP while it is closed)."""
        poller = select.poll()
        poller.register(fd, select.POLLIN | select.POLLHUP)
        while True:
            events = poller.poll(1000)
            if not any(ev & select.POLLHUP for _fd, ev in events):
                return
            time.sleep(0.5)

    def open_vhci(self):
        fd = os.open(self.vhci_path, os.O_RDWR | os.O_CLOEXEC)
        os.write(fd, bytes([VENDOR, 0x00]))            # make a primary controller now
        reply = os.read(fd, 16)
        if len(reply) >= 4 and reply[0] == VENDOR:
            self.index = int.from_bytes(reply[2:4], 'little')
        return fd

    def session(self, port_fd):
        """One connection: the controller exists until the host closes its end. Returns when it does."""
        vhci = self.open_vhci()
        self.log(f'Bluetooth: the host gave this desk its controller (hci{self.index})')
        reader = H4Reader(FROM_CONTROLLER)
        poller = select.poll()
        poller.register(port_fd, select.POLLIN | select.POLLHUP)
        poller.register(vhci, select.POLLIN)
        try:
            while True:
                for fd, ev in poller.poll(1000):
                    if fd == port_fd:
                        if ev & select.POLLIN:
                            data = os.read(port_fd, 65536)
                            if not data:
                                return
                            for packet in reader.feed(data):
                                os.write(vhci, packet)
                        elif ev & select.POLLHUP:
                            return
                    elif fd == vhci and ev & select.POLLIN:
                        packet = os.read(vhci, MAX_PACKET)
                        if packet and packet[0] in TO_CONTROLLER:
                            os.write(port_fd, packet)
        finally:
            os.close(vhci)
            self.log('Bluetooth: the host took the controller back')
            self.index = None

    def run(self):
        while True:
            try:
                port_fd = os.open(self.port_path, os.O_RDWR | os.O_CLOEXEC)
            except OSError:
                time.sleep(5)
                continue
            try:
                self.wait_connected(port_fd)
                self.session(port_fd)
            except OSError as exc:
                self.log(f'Bluetooth: {exc}')
                time.sleep(1)
            finally:
                os.close(port_fd)
