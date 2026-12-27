"""USB ports work only for what the agreed table allows (P309; owner, 20 December 2026: "usb ports shouldn't work except
printer, keyboard, mouse, wifi/bt dongle. usb.sticks are specifically restricted", then "go, both into this build").

  Device                                                         Allowed
  Keyboard, mouse                                                yes
  Printer                                                        yes
  Wi-Fi / Bluetooth dongle, network adapter                      yes
  USB camera (video, 0e)                                         yes on the PC itself, and on the desk of its seat
                                                                 (27 Dec 2026; never on a desk until then)
  USB stick, USB disk, phone as storage, still camera, other     blocked, in the session and on every desk

Exceptions: (1) the stick the PC starts from keeps working (it is the system); (2) "Make a new stick" in the start menu,
before anyone signs in, can still use a new stick; (3) USB sound devices (headsets) are allowed; (4) USB digital
signature tokens (owner, 20 December 2026: "let digital signature keys (usb) work"): smart card / CCID (0b) and HID
interfaces, and a token's vendor-specific interface when its ID is in usb.allow_ids; a token's storage part (a driver
CD) stays blocked. A blocked device shows
nothing to the person; it is noted in the PC's report for the administrator (and in the journal).

How (the kernel's own USB interface authorization; no extra package): every USB bus is set to leave new interfaces
unauthorized (usbN/interface_authorized_default = 0), so no driver binds to them; a udev rule (thinclient-usb udev,
for every new interface, also one that arrived authorized on a bus that came later, such as a dock's)
authorizes each new interface that the rule below allows, and the start (thinclient-usb.service, early, and again
before the session) authorizes what is allowed and de-authorizes what is not among the interfaces already there. It
works per interface, so a keyboard with a built-in card reader keeps its keys and loses its card reader. A storage
driver (usb-storage, uas, ums-*) also binds by vendor and product ID whatever class an interface declares, so a second
udev rule (thinclient-usb bound) takes it off again wherever it binds, but on the system stick, while "Make a new
stick" runs, or with the block off (review, 20 December 2026).

The rule, for one interface (decide):
  - usb.block_storage false: everything is allowed (the block is off; an owner-only switch);
  - the stick the system runs from (the disk under live-boot's medium, P274's own-device note, or any USB disk that is
    mounted or held at the time): allowed, always;
  - mass storage (08) during "Make a new stick" (its window, opened by thinclient-make-stick before sign-in only):
    allowed;
  - mass storage (08) of a USB Wi-Fi adapter in its "driver CD" mode (an ID usb_modeswitch's own rules list, such as
    Realtek's 0bda:1a2b): authorized without a driver, so usb_modeswitch can switch it (usb-storage is never bound
    by us);
  - mass storage (08) and still image (06: cameras, phones' PTP/MTP): blocked;
  - vendor-specific (ff): allowed only when the kernel has a network or Bluetooth driver for it (its modalias resolves
    to a module under drivers/net/ or drivers/bluetooth/: USB Wi-Fi such as 0bda:c820, USB Ethernet such as r8152 or
    ax88179); otherwise blocked (phones' MTP and ADB, card readers, fingerprint readers, anything else);
    vendor-specific interfaces of the devices in usb.allow_ids (signature tokens without a class of their own) too;
  - the classes in usb.allow_classes (default: 01 audio, 02 communications, 03 HID, 07 printer, 09 hub, 0a CDC data,
    0b smart card / CCID, 0e video: USB cameras, e0 wireless controller: Bluetooth, RNDIS): allowed;
  - anything else: blocked.
A desk is given a device whole only when every interface is in DESK_CLASSES (desk_may_take): sound, HID, smart card,
video (0e: a USB camera, with its microphone) and Bluetooth. Until 27 December 2026 a USB camera stayed with the PC
itself (owner, 22 December 2026); since then it goes to the desk of its seat like a headset (owner, 22 December 2026:
"make sure cam, mic, speaker work. we might use matrix voice calls and video conference in future"; 27 December 2026:
the camera inside a second desk in this build). A camera with an interface blocked here (a vendor-specific part
without a network driver, a storage part) still never reaches a desk.

Written with AI assistance (Claude Code).
"""
import fnmatch
import json
import os
import platform
import re
import time

import tcsettings

SYS_USB = os.environ.get('THINCLIENT_SYS_USB', '/sys/bus/usb/devices')
DRIVERS_PROBE = os.environ.get('THINCLIENT_USB_PROBE', '/sys/bus/usb/drivers_probe')
SYS_BLOCK = os.environ.get('THINCLIENT_SYS_BLOCK', '/sys/class/block')
MOUNTINFO = os.environ.get('THINCLIENT_MOUNTINFO', '/proc/self/mountinfo')
MODULES = os.environ.get('THINCLIENT_MODULES', '/lib/modules/' + platform.release())
MODESWITCH_RULES = tuple(os.environ.get('THINCLIENT_MODESWITCH_RULES', '/usr/lib/udev/rules.d/40-usb_modeswitch.rules:'
                                        '/lib/udev/rules.d/40-usb_modeswitch.rules').split(':'))
CONFIG = os.environ.get('THINCLIENT_USB_CONF', '/etc/thinclient/usb.json')
RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
MEDIUM = os.environ.get('THINCLIENT_MEDIUM', '/run/live/medium')            # the running slot, mounted by live-boot
OWN_DEVICE = os.environ.get('THINCLIENT_OWN_DEVICE', '/run/thinclient-own-device')   # P274: where the system came from
CMDLINE = os.environ.get('THINCLIENT_CMDLINE', '/proc/cmdline')
PROC = os.environ.get('THINCLIENT_PROC', '/proc')
MENU = os.environ.get('THINCLIENT_MENU_MARK', '/run/thinclient-menu')        # P296: the start menu is open (no session)
SYSTEM_FILE = 'usb-system.json'      # the system stick, as found at the first look of this start
BLOCKED_FILE = 'usb-blocked.json'    # every device blocked in this start (for the report)
WINDOW_FILE = 'usb-window.json'      # "Make a new stick" is running: mass storage allowed while it runs
WINDOW_OWNER = 'thinclient-make-stick'
BLOCKED_KEEP = 50
STORAGE = '08'
NEVER = ('08', '06')                 # mass storage, still image (cameras, PTP/MTP): never by a class setting
VENDOR = 'ff'
HUB = '09'
NET_DIRS = ('kernel/drivers/net/', 'kernel/drivers/bluetooth/')
DESK_CLASSES = ('01', '03', '0b', '0e', 'e0')   # what a desk may be given whole (tchost): sound, HID, tokens,
#                                                 cameras (27 December 2026), Bluetooth
PORT = re.compile(r'^\d+-\d+(\.\d+)*$')
INTERFACE = re.compile(r'^(\d+-\d+(\.\d+)*|\d+-0):\d+\.\d+$')
ROOT_HUB = re.compile(r'^usb\d+$')
NAME_SAFE = re.compile(r'[^\w .,()/+-]')

ALLOW = 'allow'
ALLOW_NO_DRIVER = 'allow-no-driver'
BLOCK = 'block'


# ---------- the rule ----------

def config(path=None):
    """The usb settings in force (tcsettings writes the file; a missing or broken one is the defaults: the block on)."""
    out = dict(tcsettings.DEFAULTS['usb'])
    try:
        with open(path or CONFIG, encoding='utf-8') as handle:
            raw = json.load(handle)
        if not tcsettings.usb_errors({'usb': dict(out, **raw)}):
            out.update(raw)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return out


def decide(iface, cfg, system=False, window=False, switch_ids=frozenset(), net_module=''):
    """(verdict, why) for one interface: {'class', 'subclass', 'protocol', 'id' ('vvvv:pppp')}. verdict: ALLOW,
    ALLOW_NO_DRIVER (authorized, never given a driver by us) or BLOCK."""
    klass = (iface.get('class') or '').lower()
    if not cfg.get('block_storage', True):
        return ALLOW, 'the USB block is off (usb.block_storage)'
    if system:
        return ALLOW, 'the stick the system runs from'
    if klass == HUB:
        return ALLOW, 'hub'
    if klass == STORAGE and window:
        return ALLOW, 'Make a new stick is running'
    if klass == STORAGE and (iface.get('id') or '').lower() in switch_ids:
        return ALLOW_NO_DRIVER, 'a Wi-Fi or modem adapter in its driver-CD mode (usb_modeswitch switches it)'
    if klass in NEVER:
        return BLOCK, {'08': 'mass storage', '06': 'camera or phone (still image, PTP/MTP)'}[klass]
    if klass == VENDOR:
        if (iface.get('id') or '').lower() in cfg.get('allow_ids', ()):
            return ALLOW, 'vendor-specific interface of a device in usb.allow_ids (a signature token)'
        if net_module:
            return ALLOW, f'network or Bluetooth driver {net_module}'
        return BLOCK, 'vendor-specific, no network or Bluetooth driver'
    if klass in cfg.get('allow_classes', ()):
        return ALLOW, f'class {klass} (usb.allow_classes)'
    return BLOCK, f'class {klass or "unknown"} is not allowed (usb.allow_classes)'


# ---------- what the kernel knows: drivers and usb_modeswitch's devices ----------

_ALIASES = None


def _module_name(path):
    return re.sub(r'\.ko(\.(xz|zst|gz))?$', '', os.path.basename(path)).replace('-', '_')


def usb_aliases(modules=None):
    """[(pattern, module, path)] for every USB alias of the running kernel's modules (loadable and built in)."""
    global _ALIASES
    if _ALIASES is not None and modules is None:
        return _ALIASES
    folder = modules or MODULES
    paths = {}
    for name in ('modules.dep', 'modules.builtin'):
        try:
            with open(os.path.join(folder, name), encoding='utf-8', errors='replace') as handle:
                for line in handle:
                    rel = line.split(':', 1)[0].strip()
                    if rel:
                        paths[_module_name(rel)] = rel
        except OSError:
            pass
    out = []
    for name in ('modules.alias', 'modules.builtin.alias'):
        try:
            with open(os.path.join(folder, name), encoding='utf-8', errors='replace') as handle:
                for line in handle:
                    parts = line.split()
                    if len(parts) == 3 and parts[0] == 'alias' and parts[1].startswith('usb:'):
                        module = parts[2].replace('-', '_')
                        out.append((parts[1], module, paths.get(module, '')))
        except OSError:
            pass
    if modules is None:
        _ALIASES = out
    return out


def net_driver(modalias, modules=None):
    """The network or Bluetooth module that would drive this interface ('' when none does)."""
    if not modalias or not modalias.startswith('usb:'):
        return ''
    for pattern, module, path in usb_aliases(modules):
        if any(path.startswith(d) for d in NET_DIRS) and fnmatch.fnmatchcase(modalias, pattern):
            return module
    return ''


def switch_ids(paths=None):
    """The USB IDs ('vvvv:pppp') usb_modeswitch's own udev rules switch (its "driver CD" devices)."""
    out = set()
    for path in paths or MODESWITCH_RULES:
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                text = handle.read()
        except OSError:
            continue
        for vendor, product in re.findall(r'ATTRS?\{idVendor\}=="([0-9a-fA-F]{4})",\s*ATTRS?\{idProduct\}=='
                                          r'"([0-9a-fA-F]{4})"', text):
            out.add(f'{vendor.lower()}:{product.lower()}')
    return frozenset(out)


# ---------- sysfs ----------

def _read(path, default=''):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read().strip()
    except OSError:
        return default


def _write(path, text):
    try:
        with open(path, 'w', encoding='ascii') as handle:
            handle.write(text)
        return True
    except OSError as exc:
        log(f'could not write {text!r} to {path}: {exc.strerror or exc}')
        return False


def interface_info(path):
    """One interface's facts from sysfs (its device's ID, name, port and number with it)."""
    name = os.path.basename(path)
    port = name.split(':')[0]
    device = os.path.dirname(os.path.realpath(path))   # an interface's folder is inside its device's
    vendor, product = _read(os.path.join(device, 'idVendor')).lower(), _read(os.path.join(device, 'idProduct')).lower()
    label = ' '.join(t for t in (_read(os.path.join(device, 'manufacturer')), _read(os.path.join(device, 'product')))
                     if t)
    return {'interface': name, 'usb': port, 'path': path,
            'class': _read(os.path.join(path, 'bInterfaceClass')).lower(),
            'subclass': _read(os.path.join(path, 'bInterfaceSubClass')).lower(),
            'protocol': _read(os.path.join(path, 'bInterfaceProtocol')).lower(),
            'modalias': _read(os.path.join(path, 'modalias')),
            'authorized': _read(os.path.join(path, 'authorized'), '1'),
            'id': f'{vendor}:{product}' if vendor else '',
            'name': NAME_SAFE.sub('', label)[:60],
            'devnum': _read(os.path.join(device, 'devnum'))}


def interfaces(sys_usb=None):
    """Every USB interface there now, in port order (/sys/bus/usb/devices lists them beside their devices; a copy of
    the device tree, as the tests make, holds them inside)."""
    folder = sys_usb or SYS_USB
    found = {}
    for name in _listdir(folder):
        here = os.path.join(folder, name)
        if INTERFACE.match(name):
            found.setdefault(name, here)
        elif PORT.match(name) or ROOT_HUB.match(name):
            for inner in _listdir(here):
                if INTERFACE.match(inner):
                    found.setdefault(inner, os.path.join(here, inner))
    return [interface_info(found[n]) for n in sorted(found, key=_natural)]


def root_hubs(sys_usb=None):
    folder = sys_usb or SYS_USB
    try:
        return [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if ROOT_HUB.match(n)]
    except OSError:
        return []


def _natural(text):
    return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', text)]


# ---------- the stick the system runs from ----------

def mounted_devices(mountinfo=None):
    """{'major:minor': mount point} of every mounted file system."""
    out = {}
    try:
        with open(mountinfo or MOUNTINFO, encoding='utf-8', errors='replace') as handle:
            for line in handle:
                parts = line.split()
                if len(parts) > 4:
                    out.setdefault(parts[2], parts[4].replace('\\040', ' '))
    except OSError:
        pass
    return out


def usb_port_of_block(name, sys_block=None):
    """The USB device ('2-1', '1-2.3') a block device ('sdb', 'sdb2') sits on, or ''."""
    real = os.path.realpath(os.path.join(sys_block or SYS_BLOCK, name))
    ports = [p for p in real.split(os.sep) if PORT.match(p)]
    return ports[-1] if ports else ''


def system_sticks(sys_block=None, mountinfo=None, own_device=None, medium=None):
    """The USB devices the system runs from: [port]. The disk under live-boot's medium, and P274's note of the disk
    this start took its system from."""
    blocks = set()
    mounts = mounted_devices(mountinfo)
    folder = sys_block or SYS_BLOCK
    for majmin, point in mounts.items():
        if point == (medium or MEDIUM):
            for name in _listdir(folder):
                if _read(os.path.join(folder, name, 'dev')) == majmin:
                    blocks.add(name)
    note = {}
    for line in _read(own_device or OWN_DEVICE).splitlines():
        key, _, val = line.partition('=')
        note[key.strip()] = val.strip()
    if note.get('disk') and re.match(r'^[a-z0-9]{1,32}$', note['disk']):
        blocks.add(note['disk'])
    return sorted({p for p in (usb_port_of_block(b, folder) for b in blocks) if p})


def in_use(path, mounts):
    """True when a disk under this interface has a mounted or held partition (only the system's can be, outside the
    "Make a new stick" window: no other USB disk is ever given a driver)."""
    for here, dirs, files in os.walk(path):
        if 'dev' in files and f'{os.sep}block{os.sep}' in here:
            dev = _read(os.path.join(here, 'dev'))
            if dev and (dev in mounts or _listdir(os.path.join(here, 'holders'))):
                return True
        dirs[:] = [d for d in dirs if d not in ('power', 'subsystem', 'driver', 'firmware_node', 'holders', 'slaves')]
    return False


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


# ---------- state in /run ----------

def _state(name, default):
    try:
        with open(os.path.join(RUN, name), encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _save(name, data):
    os.makedirs(RUN, exist_ok=True)
    tmp = os.path.join(RUN, f'.{name}.{os.getpid()}')
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, indent=1)
    os.replace(tmp, os.path.join(RUN, name))


def _locked():
    import fcntl   # only on the PC
    os.makedirs(RUN, exist_ok=True)
    handle = open(os.path.join(RUN, '.usb.lock'), 'w', encoding='ascii')   # noqa: SIM115 - closed by the caller
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def known_system(now=None):
    """The system stick as found at the first look of this start, with what is found now: {port: devnum}. The devnum
    is kept, so another stick later put into the same port is not taken for the system."""
    saved = _state(SYSTEM_FILE, {})
    for port in (system_sticks() if now is None else now):
        if port not in saved:
            saved[port] = _read(os.path.join(SYS_USB, port, 'devnum'))
    return saved


def is_system(info, system):
    return info['usb'] in system and system[info['usb']] == info['devnum']


def window_open():
    """True while "Make a new stick" runs (the process that opened the window is still there)."""
    window = _state(WINDOW_FILE, {})
    pid = window.get('pid')
    if not isinstance(pid, int) or pid <= 1:
        return False
    return WINDOW_OWNER in _read(os.path.join(PROC, str(pid), 'cmdline')).replace('\0', ' ')


def before_sign_in():
    """The start menu or a new-stick start: no session, nobody signed in (P296: /run/thinclient-menu; P226)."""
    return os.path.exists(MENU) or re.search(r'(^|\s)tc_mode=makestick(\s|$)', _read(CMDLINE)) is not None


def log(text):
    try:
        import syslog   # only on the PC (imported here so tchost's tests also run where there is none)
        syslog.openlog('thinclient-usb', 0, syslog.LOG_DAEMON)
        syslog.syslog(syslog.LOG_NOTICE, text)
    except (OSError, ImportError):
        pass


def note_blocked(info, why):
    """Into the report's list (once per device and interface in this start) and the journal."""
    with _locked():
        blocked = _state(BLOCKED_FILE, [])
        key = f"{info['usb']}#{info['devnum']}"
        entry = next((b for b in blocked if b.get('key') == key), None)
        line = f"{info['class']}/{info['subclass']}/{info['protocol']}"
        if entry is None:
            entry = {'key': key, 'usb': info['usb'], 'id': info['id'], 'name': info['name'], 'interfaces': [],
                     'why': why, 'time': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
            blocked.append(entry)
        if line in entry['interfaces']:
            return
        entry['interfaces'].append(line)
        _save(BLOCKED_FILE, blocked[-BLOCKED_KEEP:])
    log(f"blocked: USB device {info['id'] or '?'} ({info['name'] or 'no name'}) on port {info['usb']}, interface "
        f"{info['interface']} class {line}: {why}")


# ---------- acting ----------

class Rule:
    """The rule with what it needs from this PC, looked up once per run."""

    def __init__(self, cfg=None, system=None, window=None):
        self.cfg = cfg or config()
        self.system = known_system() if system is None else system
        self.window = window_open() if window is None else window
        self._switch = None

    def switch(self):
        if self._switch is None:
            self._switch = switch_ids()
        return self._switch

    def verdict(self, info, mounts=None):
        system = is_system(info, self.system) or (mounts is not None and info['class'] == STORAGE
                                                  and info['authorized'] == '1' and in_use(info['path'], mounts))
        klass = info['class']
        return decide(info, self.cfg, system=system, window=self.window,
                      switch_ids=self.switch() if klass == STORAGE else frozenset(),
                      net_module=net_driver(info['modalias']) if klass == VENDOR and self.cfg.get('block_storage', True)
                      else '')


def authorize(infos):
    """Authorize first, then ask for drivers (the kernel's advice for drivers that need several interfaces)."""
    for info in infos:
        _write(os.path.join(info['path'], 'authorized'), '1')
    for info in infos:
        if info.get('probe', True):
            _write(DRIVERS_PROBE, info['interface'])


def apply(close=False):
    """Set every bus and every interface there now as the rule says. Returns {'allowed', 'blocked', 'kept'}."""
    if close:
        try:
            os.unlink(os.path.join(RUN, WINDOW_FILE))
        except OSError:
            pass
    rule = Rule()
    on = rule.cfg.get('block_storage', True)
    _save(SYSTEM_FILE, rule.system)
    for hub in root_hubs():
        if _read(os.path.join(hub, 'interface_authorized_default')) != ('0' if on else '1'):
            _write(os.path.join(hub, 'interface_authorized_default'), '0' if on else '1')
    mounts = mounted_devices()
    allow, out = [], {'allowed': 0, 'blocked': 0, 'kept': 0}
    for info in interfaces():
        verdict, why = rule.verdict(info, mounts)
        if verdict == BLOCK:
            out['blocked'] += 1
            if info['authorized'] != '0':
                _write(os.path.join(info['path'], 'authorized'), '0')
            note_blocked(info, why)
        elif info['authorized'] == '0':
            allow.append(dict(info, probe=verdict == ALLOW))
            out['allowed'] += 1
        else:
            out['kept'] += 1
    authorize(allow)
    log(f"applied: block {'on' if on else 'off'}; system stick {', '.join(sorted(rule.system)) or 'none (not a stick)'}"
        f"; {out['allowed']} interface(s) allowed now, {out['blocked']} blocked, {out['kept']} already in use"
        + ('; Make a new stick is running' if rule.window else ''))
    return out


def udev(devpath, sys_root='/sys'):
    """A USB device or interface was added (the udev rule): a new bus is closed, a new interface decided."""
    path = os.path.join(sys_root, devpath.lstrip('/'))
    name = os.path.basename(path)
    cfg = config()
    if ROOT_HUB.match(name):
        _write(os.path.join(path, 'interface_authorized_default'), '0' if cfg.get('block_storage', True) else '1')
        return 'bus'
    if not INTERFACE.match(name):
        return 'device'
    info = interface_info(path)
    if info['authorized'] != '0':
        # Already authorized (review, 20 December 2026): a device behind a bus that came after the start (a USB-C or
        # Thunderbolt dock) can appear before thinclient-usb closed that bus. It is decided all the same, with the
        # system stick kept (its device, or a disk of it that is mounted or held).
        verdict, why = Rule(cfg).verdict(info, mounted_devices())
        if verdict != BLOCK:
            return 'already'
        _write(os.path.join(info['path'], 'authorized'), '0')
        note_blocked(info, why)
        return 'blocked'
    verdict, why = Rule(cfg).verdict(info)
    if verdict == BLOCK:
        note_blocked(info, why)
        return 'blocked'
    authorize([dict(info, probe=verdict == ALLOW)])
    return verdict


STORAGE_DRIVERS = re.compile(r'^(usb-storage|uas|ums-[a-z0-9_-]+)$')


def bound(devpath, driver, sys_root='/sys'):
    """A driver was bound to a USB interface (the udev rule's "bind"). usb-storage and uas also bind by vendor and
    product ID, whatever class an interface declares (review, 20 December 2026: a device that says it is a smart card
    with a storage maker's ID), and a driver-CD interface authorized for usb_modeswitch must never become a disk: a
    storage driver on any interface is taken off again (the interface de-authorized), except on the system stick, while
    "Make a new stick" runs, or with the block off."""
    if not STORAGE_DRIVERS.match(driver or ''):
        return 'other'
    path = os.path.join(sys_root, devpath.lstrip('/'))
    if not INTERFACE.match(os.path.basename(path)):
        return 'other'
    cfg = config()
    if not cfg.get('block_storage', True):
        return 'allowed'
    info = interface_info(path)
    rule = Rule(cfg)
    if is_system(info, rule.system) or in_use(info['path'], mounted_devices()):
        return 'system'
    if rule.window:
        return 'allowed'
    _write(os.path.join(info['path'], 'authorized'), '0')
    note_blocked(info, f'storage driver {driver} bound (by its ID)')
    return 'blocked'


def open_window(pid):
    """"Make a new stick" starts (before sign-in only): mass storage is allowed while that process runs."""
    if not before_sign_in():
        log('refused: a new-stick window outside the start menu')
        return False
    if WINDOW_OWNER not in _read(os.path.join(PROC, str(pid), 'cmdline')).replace('\0', ' '):
        log(f'refused: a new-stick window for process {pid}, which is not {WINDOW_OWNER}')
        return False
    _save(WINDOW_FILE, {'pid': pid, 'opened': time.strftime('%Y-%m-%dT%H:%M:%S%z')})
    rule = Rule(window=True)
    waiting = [dict(i, probe=True) for i in interfaces() if i['class'] == STORAGE and i['authorized'] == '0'
               and rule.verdict(i)[0] == ALLOW]
    authorize(waiting)
    log(f'Make a new stick: mass storage allowed while it runs ({len(waiting)} stick(s) waiting given a driver)')
    return True


def desk_may_take(classes, authorized=('1',), vendor_ok=False):
    """tchost: a USB device may go to a desk whole only when every interface is sound, HID, smart card, video (a USB
    camera, since 27 December 2026) or Bluetooth (vendor-specific too for a device in usb.allow_ids: vendor_ok), and
    none was blocked here: a blocked class never reaches a desk. QEMU passes a device whole, so a token with a storage
    part, or a camera with a blocked vendor-specific part, stays with the PC."""
    allowed = DESK_CLASSES + ((VENDOR,) if vendor_ok else ())
    return bool(classes) and all(c in allowed for c in classes) and all(a != '0' for a in authorized)


def report():
    """The "USB devices (P309)" section of the support report: plain lines."""
    cfg = config()
    system = _state(SYSTEM_FILE, {})
    lines = [f"USB block: {'on' if cfg.get('block_storage', True) else 'off (usb.block_storage is false)'}",
             'allowed classes: ' + ' '.join(cfg.get('allow_classes', ())) + ' (and hubs; vendor-specific only with a '
             'network or Bluetooth driver)',
             'system stick: ' + (', '.join(f'port {p} (device {d})' for p, d in sorted(system.items())) or
                                 'none (not started from a stick, or not looked yet)'),
             f"Make a new stick window: {'open' if window_open() else 'closed'}"]
    blocked = _state(BLOCKED_FILE, [])
    lines.append(f'blocked in this start: {len(blocked)}' + ('' if blocked else ' (none)'))
    for b in blocked:
        lines.append(f"  {b.get('time', '')} port {b.get('usb', '?')} {b.get('id') or '?'} "
                     f"{b.get('name') or '(no name)'}: interfaces {', '.join(b.get('interfaces', []))}: {b.get('why')}")
    present = [i for i in interfaces() if i['authorized'] == '0']
    lines.append(f'not authorized now: {len(present)}' + ''.join(
        f"\n  port {i['usb']} {i['id'] or '?'} {i['name'] or '(no name)'} interface {i['interface']} class "
        f"{i['class']}/{i['subclass']}/{i['protocol']}" for i in present))
    return '\n'.join(lines)
