"""The PC as a small host for desk VMs (P281; owner, 16 December 2026: two users sharing one thin client with two sets
of monitor, keyboard and mouse; "can we run thinclient over kvm?"; "i suggest you get everything into one build one
default image"; "we'll always have 8gb min. so give 2 desks and a builvm by default ... 1st priority to desk-1, 2nd to
desk-2 and build.vm gets least priority on resources"; "yes, capped by graphic ports"; 17 December 2026: "i need next
thinclient build.. the one with multiple desks and build.vm").

One image. At every start thinclient-host decides (decide) whether this PC runs as today (one desk directly on the PC,
"native") or as a host ("host"):

  1. the host is switched on (host.enabled, from this PC's own signed settings as last applied; on by default);
  2. this is not a desk VM itself (tc_desk= on the kernel line) and not an install, remove, erase, reset or new-stick
     start (tc_mode=);
  3. the thin client started from this PC's own disk, installed there with "Erase this PC and install the thin client
     only" (its own slot partition, P274's own-device lookup); never from a stick or a USB disk, and never next to
     Windows (the office desktop option): there the PC runs one desk (owner, 23 December 2026: "its either a lone_TC
     or a windows client (WC)"; "ok" to dropping desks next to Windows). A PC next to Windows that ran desks before
     keeps its TC_DESKS as it is (the room taken from Windows stays; nothing is shown); the code of desks next to
     Windows is kept at the tag archive/tc-next-to-windows-20261223;
  4. the PC has virtualization (/dev/kvm) and QEMU is in the image;
  5. the PC has at least host.min_memory_gb of memory (8 by default, as sold: MemTotal is a little less); desk 2 and
     more only from host.second_desk_memory_gb (16; owner, 21 December 2026: "if 8gb, one desk and one buildvm ...
     if 16gb, second desk is available"): under it the host runs desk 1 alone, as a desk VM, so added memory brings
     desk 2 at the next start with no setting changed;
  6. its graphics can drive at least two monitors at once (the desks are capped by that number and host.desks_max);
     how many are connected at the start does not count since 21 December 2026 (host.min_monitors 1): desk 2 starts
     when a monitor is plugged in later, on whichever free port it is plugged into (follow_monitors);
  7. the desks' own disks have a place: TC_DESKS, a small partition of our own made once in free space on the same
     disk (never another system's space).

Otherwise the reason goes to the journal and the support report, never to the screen, and the PC runs one desk as
today. A PC started from a stick that would pass 4 to 6 shows one agreed line on the first-start page (owner, 17
December 2026): "This PC can run more desks. Ask your administrator to install the thin client on it."

As a host, each desk is its own thin client in a VM (QEMU/KVM): the same system (this PC's running slot, read-only,
so an update reaches every desk at once), its own small disk on TC_DESKS (TC_DATA and TC_VAULT: its own enrolment,
approval code, private-network identity and sign-in), its own monitor, keyboard and mouse. The host shows nothing of
its own but the agreed texts on a desk's monitor ("Desk 2 is starting…", "Desk 2 could not start. The other desks
keep working. Restart the PC, or tell IT."); every desk shows a small "Desk 1" label in its top corner.

The PC itself stays a thin client of its own (owner, 17 December 2026: "The PC joins too"): its own enrolment,
approval, private-network node (admin SSH, tc-diag, the build VM's port) and settings. A new PC first shows its own
first-start and approval pages on monitor 1, labelled "This PC"; an already-installed PC keeps its enrolment, node and
vault as the host. The desks start once the host has joined.

Desk N starts when its monitor is connected (desk 1 always): a desk with nothing connected takes no resources. A
keyboard belongs to the desk whose screen asked for it (owner, 18 December 2026: bound by a key press, not by the order
things are plugged in): a desk's monitor without a keyboard shows "Desk N: press any key on the keyboard for this
screen."; a key on a free keyboard binds it, with the mouse and the rest on its hub or receiver, to that desk. Its
keyboards and mice are passed to its VM only (the VM takes them whole, evdev grab; the host's own screen ignores every
input); Bluetooth-only USB adapters, USB sound and USB cameras (with their microphones; since 27 December 2026) go to
the desk whose seat they are on; the PC's own sound and the PC's own built-in USB camera go to desk 1. A Wi-Fi +
Bluetooth dongle, any USB network adapter and the PC's built-in Bluetooth stay with the PC; the PC's Bluetooth is lent
to one desk at a time for its phone sign-in (tcbt.py, owner, 18 December 2026).

Priorities (systemd slices under thinclient-host.slice): desk 1 first (highest processor and disk weight, its memory
protected), desk 2 next, then desks 3 and 4. The build VM (P279) is not under it: its own top-level tcbuildvm.slice
(CPUWeight=idle) keeps it last against the kiosk and every desk.

Every limit is in this module (the owner's rule: defaults and ranges in one place; the signed settings' ranges are in
tcsettings). Used by thinclient-host. Written with AI assistance (Claude Code).
"""
import copy
import errno
import hashlib
import hmac
import json
import os
import re
import socket
import struct
import subprocess
import time
import uuid

import tcown
import tcsettings
import tcshort
import tcusb

RUN = os.environ.get('THINCLIENT_HOST_RUN', '/run/thinclient/host')
MODE_FILE = os.path.join(RUN, 'mode.json')
SUGGEST_FILE = os.path.join(RUN, 'suggest-install')       # read by thinclient-enrol (the first-start page)
DESKS_MOUNT = os.path.join(RUN, 'desks')                   # TC_DESKS, mounted by thinclient-host mode
SWAY_CONFIG = os.path.join(RUN, 'sway.config')
SWAY_SOCKET = '/run/thinclient-host-screen/ipc.sock'
WAYLAND_DIR = '/run/thinclient-host-screen'                # the host screen's runtime folder (sway's Wayland socket)
WAYLAND_DISPLAY = 'wayland-1'
CMDLINE = os.environ.get('THINCLIENT_CMDLINE', '/proc/cmdline')
MEMINFO = os.environ.get('THINCLIENT_MEMINFO', '/proc/meminfo')
KVM = os.environ.get('THINCLIENT_KVM', '/dev/kvm')
CPUINFO = os.environ.get('THINCLIENT_CPUINFO', '/proc/cpuinfo')
KVM_MODULES = {'vmx': 'kvm_intel', 'svm': 'kvm_amd'}   # the processor's flag and the module that makes /dev/kvm
KVM_MODPROBE_SECONDS = 20     # loading the module may take at most this
KVM_SETTLE_SECONDS = 10       # then udev is given at most this to finish what is queued (it ends at once with /dev/kvm)
KVM_WAIT_SECONDS = 5          # then /dev/kvm is looked for this long, every KVM_WAIT_STEP
KVM_WAIT_STEP = 0.25
QEMU = os.environ.get('THINCLIENT_QEMU', '/usr/bin/qemu-system-x86_64')
SYS_DRM = os.environ.get('THINCLIENT_SYS_DRM', '/sys/class/drm')
SYS_INPUT = os.environ.get('THINCLIENT_SYS_INPUT', '/sys/class/input')
SYS_USB = os.environ.get('THINCLIENT_SYS_USB', '/sys/bus/usb/devices')
DEV_DRI = os.environ.get('THINCLIENT_DEV_DRI', '/dev/dri')
MEDIUM = tcown.MEDIUM                                       # the running slot, mounted by live-boot
TEST_MARK = os.environ.get('THINCLIENT_TEST_ENV', '/etc/thinclient/kiosk-test.env')   # a virtual PC's test image only

NATIVE, HOST, DESK = 'native', 'host', 'desk'
DESKS_LIMIT = 4               # the owner's cap (16 December 2026): up to 4 desks on one PC
DESKS_LABEL = 'TC_DESKS'      # the desks' disks: a partition of our own on the PC's own disk
DESKS_PART_MB = 1024          # made once in the largest free space: 4 desk disks and the host's kept files
DESK_DISK_MB = 192            # each desk's own disk (sparse): TC_DATA and TC_VAULT, as on a stick
DESK_DATA_MB = 120            # its TC_DATA (ext4), then TC_VAULT (raw; the desk makes its vault at its first start)
DESK_VAULT_MB = 64
HOST_RESERVE_MB = 1024        # what the host keeps for itself (its screen, QEMU's own memory) when sharing memory out
DESK_MEMORY_AUTO = (1536, 4096)   # the default share per desk stays within this (owner's sizing: about 3-4 GB a desk)
MEMORY_SOLD_SHARE = 90        # a PC sold as N GB shows at least this share of it as MemTotal
TEST_FLOOR_FILE = os.environ.get('THINCLIENT_HOST_TEST_FLOOR', '/etc/thinclient/host-test-floor-mb')
TEST_MIN_MB = 2048            # a virtual PC's test image only: the memory floor is this (tc_host_test_mb= may lower it)
DESK_CPU_WEIGHTS = {1: 1000, 2: 400, 3: 200, 4: 100}       # the slices' CPUWeight and IOWeight (build VM: P279's own)
DESK_OOM = {1: -600, 2: -300, 3: -100, 4: 0}               # the build VM's is 1000: it is ended first
READY_SECONDS = 600           # a desk that has not shown its first page by then "could not start"
WAKE_KEYS = True              # a key or button on an asleep desk's seat starts it again
STOPPING_SECONDS = 180       # a desk that said "stopping" and ended within this went to sleep; otherwise it restarts
POWER_OFF_GRACE_SECONDS = 60  # every desk asleep for this long, nothing busy: the PC powers off (P251, as a desk did)
AGENT_LINE_MAX = 65536        # one message between a desk and the host
GRAB_TOGGLE = 'ctrl-scrolllock'   # QEMU's key to hand a grabbed device back (cannot be switched off); the host screen
#                                   ignores all input anyway, so the keys only pause that desk's keyboard or mouse
SLICE = 'thinclient-host.slice'
DESK_SLICE = 'thinclient-host-desk{}.slice'
DESK_UNIT = 'thinclient-desk@{}.service'
DESK_USER = 'tcdesk{}'
AGENT_PORT = 'in.unformat.desk'   # the desk's virtio-serial port (/dev/virtio-ports/in.unformat.desk inside the desk)
BT_PORT = 'in.unformat.bt'        # the desk's Bluetooth channel (tcbt.PORT): the PC's controller, while lent to it
BLUETOOTH_ASKS = ('want', 'done')   # what a desk may say about the shared Bluetooth
# Each desk of a multi-desk PC enrols by itself, with its own one-time approval code on its own monitor (owner,
# 19 December 2026: the desks' keys service of P295 was removed completely, "remove it completely"). Over its channel a
# desk asks its host, on a Universal Client, for the PC's enrolment ({"enrol": "want"}), so it shows no first-start
# page, and for the PC's private-network node name ({"pcname": "want"}): a desk is named <PC's node name>-d<N> (owner,
# 19 December 2026, "go A"). The host answers {"pcname": "<name>"}, or {"pcname": "none"} when it knows none.
DESK_ASKS = ('enrol', 'pcname')
# A desk also tells its host whether it has joined its private network ({"joined": true}) or shows its approval code
# ({"joined": false}), so the keyboard prompt says what comes next only on a desk that has not joined yet.
DESK_JOINED_MARK = 'desk{n}-joined'   # on TC_DESKS: desk N has joined its private network (removed with its disk)
# P198 "Switch off" from the person's menu on a desk (agreed 25 December 2026). Each desk tells its host whether someone
# is signed in there ({"signed_in": true | false}, thinclient-profile-ctl's presence, at once when it changes and every
# RESEND seconds). A desk whose signed-in person chose Switch off asks {"switch-off": "ask"}; the host answers
# {"switch-off": one of SWITCH_OFF_ANSWERS} (switch_off_answer). After the person's sign-out the desk says
# {"switch-off": "go"} and shuts itself down; the host then powers the PC off once that desk has stopped, if still no
# other desk has someone signed in and nothing is being written; otherwise only that desk sleeps (as at P251).
SWITCH_OFF_ASKS = ('ask', 'go')
SWITCH_OFF_ANSWERS = ('ok', 'other-desk-signed-in', 'busy', 'kept-on', 'failed')   # = tcpower.HOST_ANSWERS
PC_NAME_FILE = os.environ.get('THINCLIENT_NODE_NAME', '/run/thinclient/node-name')   # thinclient-tailnet, after a join
TABLE = 'thinclient_host'
# LocalSend for desks (P326 with P281; owner, 21 December 2026): one port of the PC forwarded to each desk's own
# LocalSend port, host.localsend_port + desk - 1; the PC's thinclient-localsend announces the desk and opens the port
# to the office network only while someone is signed in there (tclocalsend.DeskRelay).
LOCALSEND_GUEST_PORT = 53317      # tclocalsend.PORT

# The owner's agreed texts (17 December 2026; decision log "P281 screens"). Nothing else is shown by the host.
TEXT_STARTING = 'Desk {n} is starting…'
TEXT_FAILED = 'Desk {n} could not start. The other desks keep working. Restart the PC, or tell IT.'
# The "D1", "D2" label of 19 December 2026 (left of the page's user icon) is gone: owner, 20 December 2026, "pl move that
# to within user menu. Also add TS ver. in user menu". The Desk page shows the desk (tc_desk) and the short number
# (tc_version) in its user menu; the kiosk's extension gives them (thinclient-consent-host "tc-info").
TEXT_SUGGEST = 'This PC can run more desks. Ask your administrator to install the thin client on it.'
TEXT_THIS_PC = 'This PC'   # owner, 17 December 2026: the host's own first-start and approval pages carry this label
# Binding a keyboard to a desk by a key press (owner, 18 December 2026; decision log "P281 keyboards by key press").
TEXT_PRESS_KEY = 'Desk {n}: press any key on the keyboard for this screen.'
TEXT_PLUG_KEYBOARD = 'Desk {n}: plug in a keyboard and mouse for this screen.'
PRESS_KEY, PLUG_KEYBOARD = 'press-key', 'plug-keyboard'   # a desk's prompt (thinclient-host writes desk{N}.prompt)
# Under TEXT_PRESS_KEY, only while that desk has not joined its private network yet (owner, 19 December 2026, "go A,
# texts fine"). Its own bar (desk{N}hint), one line lower.
TEXT_PRESS_KEY_HINT = 'Then this desk shows its approval code.'
# A second monitor on a PC that cannot offer one more desk (owner, 22 December 2026, Table 3 of the next thin-client
# update, option B: "agree all eight screens and option a"): a short text on that monitor, never a mirrored picture.
# On a host held to desk 1 by its memory (under host.second_desk_memory_gb; {gb} is that setting, 16 by default), across
# every monitor port no desk has (sway_config's "spare" bar):
TEXT_NO_SECOND_DESK = 'A second desk needs {gb} GB of memory in this PC. Ask IT.'
# On a host that already runs its most desks (host.desks_max, or as many monitors as its graphics drive), the same bar:
TEXT_ALL_DESKS = 'This PC already runs all the desks it can.'
# On a PC that runs one desk directly (native: virtualization off, too few cores, too little memory, graphics for one
# monitor, a stick start, host.enabled off), on every monitor but the Desk's (the kiosk's "onedesk" bar, onedesk_plan).
# Not next to Windows: there the other monitors show nothing (screens table of 24 December 2026).
TEXT_ONE_DESK = 'This PC can run one desk only.'
SPARE_MEMORY, SPARE_FULL = 'memory', 'full'   # why a host's monitor port has no desk (the spare bar's argument)
HINT_LINE_GAP = 1.5           # the hint's line sits this many line heights below the prompt's
HINT_AFTER_SECONDS = 1.0      # the hint's bar is shown this long after the prompt's, so it is drawn over it

# The host is a thin client of its own too (owner, 17 December 2026: "The PC joins too"): its own enrolment, approval,
# private-network node and settings. Until it has joined, its monitor 1 shows its own first-start or approval page (the
# kiosk, labelled "This PC") and no desk starts; then the host screen takes over and the desks start.
ENROL_FLAG = os.environ.get('THINCLIENT_ENROL_FLAG', '/run/thinclient/enrol-needed')        # thinclient-enrol
APPROVAL_FLAG = os.environ.get('THINCLIENT_APPROVAL_FLAG', '/run/thinclient/approval-needed')   # thinclient-tailnet
JOINED_FILE = os.environ.get('THINCLIENT_TAILNET_IP', '/run/thinclient/tailnet-ip')          # joined at this start
TAILNET_CONF = os.environ.get('THINCLIENT_TAILNET_CONF', '/etc/thinclient/tailnet.json')
JOINED_MARK = 'host-joined'   # on TC_DESKS: this PC has joined its private network before (its own approval is done)

GIB = 1024 ** 3
MIB = 1024 ** 2
INTERNAL_CONNECTORS = ('eDP', 'LVDS', 'DSI')
# Kernel command-line keys a desk never takes from the host's line: what the start came from, how to start, modes.
HOST_ONLY_KEYS = ('BOOT_IMAGE', 'boot', 'initrd', 'live-media', 'live-media-path', 'live-media-timeout', 'toram',
                  'tc_slot', 'tc_esp', 'tc_boot', 'tc_loader', 'tc_route', 'tc_data', 'tc_mode', 'tc_os', 'systemd.unit',
                  'tc_ids', 'tc_desk', 'tc_desks', 'tc_desk_gl', 'tc_host_test_mb', 'quiet', 'splash', 'tc_short')


# ---------- the settings ----------

def settings(path):
    """The host settings in force: this PC's own signed settings as last applied (the copy kept on TC_DESKS, so they
    apply at the start before the settings arrive), each value checked again with tcsettings' ranges; the defaults
    when there is none or it does not pass."""
    out = copy.deepcopy(tcsettings.DEFAULTS['host'])
    try:
        with open(path, encoding='utf-8') as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return out
    return checked_settings(raw) or out


def checked_settings(raw):
    """raw (host.json) as complete host settings, or None when it is not a valid one."""
    if isinstance(raw, dict):
        raw = {k: v for k, v in raw.items() if k not in tcsettings.RETIRED['host']}
    if not isinstance(raw, dict) or set(raw) - set(tcsettings.DEFAULTS['host']):
        return None
    merged = dict(copy.deepcopy(tcsettings.DEFAULTS['host']), **raw)
    if tcsettings.host_errors(merged):
        return None
    return merged


def host_ready(joined_before, enrol_flag=None, approval_flag=None, joined_file=None, tailnet_conf=None):
    """True when the PC itself is set up as its own thin client, so the desks may start: no enrolment page and no
    approval page is needed, and it has joined its private network (at this start, or before: joined_before), or its
    settings give it no private network at all. False: monitor 1 shows the PC's own page (the kiosk, "This PC")."""
    enrol_flag = enrol_flag or ENROL_FLAG
    approval_flag = approval_flag or APPROVAL_FLAG
    joined_file = joined_file or JOINED_FILE
    tailnet_conf = tailnet_conf or TAILNET_CONF
    if os.path.exists(enrol_flag) or os.path.exists(approval_flag):
        return False
    if os.path.exists(joined_file) or joined_before:
        return True
    try:
        with open(tailnet_conf, encoding='utf-8') as handle:
            conf = json.load(handle)
        return isinstance(conf, dict) and not conf.get('login_server')
    except (OSError, ValueError):
        return False


# ---------- the PC ----------

def cmdline(path=None):
    try:
        with open(path or CMDLINE, encoding='utf-8', errors='replace') as handle:
            return handle.read().strip()
    except OSError:
        return ''


def cmdline_value(line, key):
    for word in line.split():
        if word == key:
            return ''
        if word.startswith(key + '='):
            return word[len(key) + 1:]
    return None


def memory_mb(meminfo=MEMINFO):
    """The PC's memory in MiB (MemTotal), 0 when unknown."""
    try:
        with open(meminfo, encoding='ascii', errors='replace') as handle:
            for line in handle:
                if line.startswith('MemTotal:'):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


SYS_CPU = os.environ.get('THINCLIENT_SYS_CPU', '/sys/devices/system/cpu')


def cpu_cores(sys_cpu=None):
    """The processor's cores (not threads: a 2-core processor with Hyper-Threading has 2), as the kernel's topology
    lists them for the online processors; the thread count when the topology cannot be read."""
    base = sys_cpu or SYS_CPU
    cores = set()
    try:
        names = os.listdir(base)
    except OSError:
        names = []
    for name in names:
        if not re.fullmatch(r'cpu\d+', name):
            continue
        topo = os.path.join(base, name, 'topology')
        package, core = _read(os.path.join(topo, 'physical_package_id')), _read(os.path.join(topo, 'core_id'))
        if core.lstrip('-').isdigit():
            cores.add((package, core))
    return len(cores) or threads()


def connected_monitors(found):
    """How many monitors are connected now (outputs())."""
    return sum(1 for o in found if o.get('connected'))


def minimums_met(cfg, cores, monitors):
    """(True, '') when the PC has host.min_cpu_cores cores and host.min_monitors monitors connected (owner,
    19 December 2026); else (False, why). Desk VMs and the build VM run only then."""
    if cores < cfg['min_cpu_cores']:
        return False, (f"{cores} processor core(s), under the {cfg['min_cpu_cores']} desks need "
                       '(host.min_cpu_cores)')
    if monitors < cfg['min_monitors']:
        return False, (f"{monitors} monitor(s) connected at the start, under the {cfg['min_monitors']} desks need "
                       '(host.min_monitors)')
    return True, ''


def threads():
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def memory_floor_mb(cfg, line='', test=False, test_file=None):
    """The least MemTotal (MiB) a host needs: host.min_memory_gb as sold. A virtual PC's test image only (TEST_MARK)
    may lower it, with tc_host_test_mb= on the kernel line or a number in TEST_FLOOR_FILE (a test round's addition to
    the image); never on a real thin client (its image has no TEST_MARK)."""
    return _floor_mb(cfg['min_memory_gb'], line, test, test_file)


def second_desk_floor_mb(cfg, line='', test=False, test_file=None):
    """The least MemTotal (MiB) for desk 2 and more: host.second_desk_memory_gb as sold (owner, 21 December 2026). A
    virtual PC's test image takes the same lowered floor as memory_floor_mb, so a test round still runs two desks."""
    return _floor_mb(cfg['second_desk_memory_gb'], line, test, test_file)


def _floor_mb(gb, line, test, test_file):
    floor = gb * 1024 * MEMORY_SOLD_SHARE // 100
    if test:
        value = cmdline_value(line, 'tc_host_test_mb') or _read(test_file or TEST_FLOOR_FILE)
        if value and value.isdigit():
            return max(TEST_MIN_MB // 2, int(value))
    return floor


def shared_mb(meminfo=MEMINFO):
    """What the PC holds in shared memory now (Shmem, MiB): its memory-only file systems, chiefly the running system
    when it was copied into memory at the start (toram). Found on an 8 GB laptop, 21 December 2026:
    the host used about 2 GB, 1.7 GB of it shared, which the desks' memory split did not count."""
    try:
        with open(meminfo, encoding='ascii', errors='replace') as handle:
            for line in handle:
                if line.startswith('Shmem:'):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _bits(text):
    """A sysfs capability bitmap ("120013" or "ff 0 1f": words of the machine's long, most significant first)."""
    value = 0
    for i, word in enumerate(reversed(text.split())):
        value |= int(word, 16) << (64 * i)
    return value


def _read(path, default=''):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read().strip()
    except OSError:
        return default


# ---------- monitors ----------

DRM_IOCTL_MODE_GETRESOURCES = 0xC04064A0   # _IOWR('d', 0xA0, struct drm_mode_card_res), 64 bytes


def crtcs(card, dev_dri=DEV_DRI):
    """How many monitors this graphics card can drive at once (its CRTCs, from the kernel's DRM_IOCTL_MODE_
    GETRESOURCES with no arrays: the counts only), None when it cannot be asked."""
    import fcntl   # Linux only (the tests also run elsewhere)
    try:
        fd = os.open(os.path.join(dev_dri, card), os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        buf = bytearray(64)
        fcntl.ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, buf, True)
        _fbs, count_crtcs, _connectors, _encoders = struct.unpack_from('<IIII', buf, 32)
        return count_crtcs
    except OSError:
        return None
    finally:
        os.close(fd)


def outputs(sys_drm=SYS_DRM):
    """The PC's monitor ports, in desk order: [{'name': 'HDMI-A-1' (as sway names it), 'card': 'card0', 'connected',
    'internal', 'mode': (width, height) or None}]. Order: card, a built-in panel first, then the kernel's connector
    number (its own order of the ports), else the name. Writeback connectors (no monitor) are left out."""
    found = []
    try:
        names = sorted(os.listdir(sys_drm))
    except OSError:
        return []
    for entry in names:
        match = re.fullmatch(r'(card\d+)-(.+)', entry)
        if not match or match.group(2).startswith('Writeback'):
            continue
        base = os.path.join(sys_drm, entry)
        if not os.path.exists(os.path.join(base, 'status')):
            continue
        name = match.group(2)
        modes = _read(os.path.join(base, 'modes')).split('\n')
        mode = None
        found_mode = re.fullmatch(r'(\d+)x(\d+)\S*', modes[0].strip()) if modes and modes[0] else None
        if found_mode:
            mode = (int(found_mode.group(1)), int(found_mode.group(2)))
        connector_id = _read(os.path.join(base, 'connector_id'))
        found.append({
            'name': name, 'card': match.group(1),
            'connected': _read(os.path.join(base, 'status')) == 'connected',
            'internal': name.split('-')[0] in INTERNAL_CONNECTORS,
            'mode': mode,
            '_key': (int(match.group(1)[4:]), 0 if name.split('-')[0] in INTERNAL_CONNECTORS else 1,
                     int(connector_id) if connector_id.isdigit() else 1 << 30, _natural(name)),
        })
    found.sort(key=lambda o: o['_key'])
    for item in found:
        del item['_key']
    return found


def _natural(text):
    return [int(part) if part.isdigit() else part for part in re.split(r'(\d+)', text)]


def capacity(found, crtc_count=crtcs):
    """How many monitors the PC can drive at once: per card, the fewer of its ports and its CRTCs (its ports when the
    card cannot be asked)."""
    total = 0
    for card in sorted({o['card'] for o in found}):
        ports = sum(1 for o in found if o['card'] == card)
        count = crtc_count(card)
        total += min(ports, count) if count else ports
    return total


def desk_outputs(found, desks, pins=()):
    """{desk: output name} for desks 1..desks: pinned ports first (host.seats' {"desk", "output"}), the rest in port
    order (outputs), the ports with a monitor connected before the empty ones (21 December 2026: a host may start with
    one monitor, which must be desk 1's whichever port it is on); a port pinned to a desk above desks is left out."""
    out, used = {}, set()
    names = [o['name'] for o in found]
    for pin in pins:
        if 'output' in pin and pin['desk'] <= desks and pin['output'] in names and pin['desk'] not in out:
            out[pin['desk']] = pin['output']
            used.add(pin['output'])
    free = [o['name'] for o in found if o.get('connected') and o['name'] not in used] + \
        [o['name'] for o in found if not o.get('connected') and o['name'] not in used]
    for desk in range(1, desks + 1):
        if desk not in out and free:
            out[desk] = free.pop(0)
    return out


def follow_monitors(by_desk, connected, pins=(), running=()):
    """A monitor plugged in after the start (owner, 21 December 2026: the second desk starts by plugging in a monitor,
    then a key on its own keyboard): when it is on a port no desk has, the lowest desk above 1 that is not running and
    whose own port has no monitor takes that port. Pinned desks and ports (host.seats' "output") never move; desk 1
    never moves (it always runs). connected: the ports with a monitor, in port order (outputs). Returns the new
    {desk: output}, or None when nothing changes."""
    pinned_desks = {p['desk'] for p in pins if 'output' in p}
    pinned_ports = {p['output'] for p in pins if 'output' in p}
    out = dict(by_desk)
    changed = False
    for port in connected:
        if port in out.values() or port in pinned_ports:
            continue
        for desk in sorted(out):
            if desk == 1 or desk in pinned_desks or desk in running or out[desk] in connected:
                continue
            out[desk] = port
            changed = True
            break
    return out if changed else None


# ---------- the decision ----------

def desk_count(cfg, monitors, mem_mb=None, second_floor_mb=None):
    """Desks on this PC: host.desks_max, capped by the monitors its graphics can drive at once and by DESKS_LIMIT; one
    only when its memory (mem_mb, MemTotal) is under second_floor_mb (host.second_desk_memory_gb as sold)."""
    count = max(0, min(cfg['desks_max'], monitors, DESKS_LIMIT))
    if mem_mb is not None and second_floor_mb is not None and mem_mb < second_floor_mb:
        count = min(count, 1)
    return count


def desk_memory(cfg, mem_mb, desks, used_mb=0):
    """Each desk VM's memory (MiB): host.desk_memory_mb, or (0) the PC's memory less what the PC already holds (used_mb:
    its shared memory, shared_mb) and less HOST_RESERVE_MB,
    shared out between the desks, within DESK_MEMORY_AUTO. A desk gives unused memory back (balloon free page
    reporting), so the shares may add up to more than the PC has; desk 1's is protected first (MemoryLow)."""
    if cfg['desk_memory_mb']:
        return cfg['desk_memory_mb']
    share = (mem_mb - max(0, used_mb) - HOST_RESERVE_MB) // max(1, desks)
    low, high = DESK_MEMORY_AUTO
    return max(low, min(high, share))


def desk_cpus(cpu_threads, desk):
    """A desk VM's processors: every thread for desk 1 (its weight gives it the lead), half for desk 2, a quarter
    after (at least 2): the weights decide who gets them under load."""
    if desk == 1:
        share = cpu_threads
    elif desk == 2:
        share = cpu_threads // 2
    else:
        share = cpu_threads // 4
    return max(2 if cpu_threads >= 2 else 1, min(cpu_threads, share))


def cpu_virtualization(cpuinfo=None):
    """'vmx' (Intel), 'svm' (AMD) or '' : what the processor says it has (the firmware may still have switched it off)."""
    text = _read(CPUINFO) if cpuinfo is None else cpuinfo
    found = re.search(r'\b(vmx|svm)\b', text)
    return found.group(1) if found else ''


def _kvm_run(command, timeout):
    """The command's exit code; None when it could not be run or did not end in time."""
    try:
        return subprocess.run(command, capture_output=True, timeout=timeout).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def kvm_present(cpuinfo=None, exists=None, run=None, sleep=time.sleep, clock=time.monotonic):
    """True when this PC has virtualization now (/dev/kvm). The one check for thinclient-host mode and
    thinclient-check-pc, so the two cannot disagree. Found on the virtual PC, 19 December 2026: at a slow start the
    mode was decided before kvm_intel had loaded, and a PC that can run two desks started with one. So "no" is said
    only after the module had its chance:
      - /dev/kvm is there: yes, at once;
      - the processor has neither vmx nor svm: no, at once (nothing to wait for);
      - otherwise its module is loaded (modprobe, at most KVM_MODPROBE_SECONDS). When the kernel refuses it (switched
        off in the firmware, or no such module) /dev/kvm cannot come: no, at once;
      - when it loaded, or modprobe could not be run or did not end: udev is given KVM_SETTLE_SECONDS, then /dev/kvm
        is looked for during KVM_WAIT_SECONDS."""
    exists = exists or (lambda: os.path.exists(KVM))
    run = run or _kvm_run
    if exists():
        return True
    flag = cpu_virtualization(cpuinfo)
    if not flag:
        return False
    loaded = run(['modprobe', '-q', KVM_MODULES[flag]], KVM_MODPROBE_SECONDS)
    if exists():
        return True
    if loaded not in (0, None):
        return False
    run(['udevadm', 'settle', f'--timeout={KVM_SETTLE_SECONDS}', f'--exit-if-exists={KVM}'], KVM_SETTLE_SECONDS + 5)
    end = clock() + KVM_WAIT_SECONDS
    while not exists():
        if clock() >= end:
            return False
        sleep(KVM_WAIT_STEP)
    return True


def decide(cfg, facts):
    """(mode, reason, suggest_install). mode: NATIVE (one desk directly on the PC, as before P281), HOST (desk VMs) or
    DESK (this is a desk VM). facts: 'line' (the kernel command line), 'own_disk', 'internal', 'desktop' (the office
    desktop option, next to Windows: one desk), 'kvm', 'qemu', 'mem_mb', 'floor_mb', 'second_floor_mb' (second_desk_floor_mb), 'monitors'
    (capacity), 'desks_part' (TC_DESKS or ''),
    'free_bytes' (largest free space on the disk, None: no GPT), 'cores' (cpu_cores), 'connected' (monitors connected,
    connected_monitors). Owner, 19 December 2026: desks only with host.min_cpu_cores cores and host.min_monitors
    monitors connected (1 since 21 December 2026); otherwise the thin client runs directly on the PC (a host that no
    longer qualifies does so at its next start, keeping its own enrolment and node)."""
    line = facts.get('line', '')
    if cmdline_value(line, 'tc_desk') is not None:
        return DESK, 'this is a desk VM (tc_desk on the kernel line)', False
    mode = cmdline_value(line, 'tc_mode')
    if mode:
        return NATIVE, f'a {mode} start: no desks', False
    enough, why_not = minimums_met(cfg, facts.get('cores', 0), facts.get('connected', 0))
    could = (facts.get('kvm') and facts.get('qemu') and facts.get('mem_mb', 0) >= facts.get('floor_mb', 1 << 62)
             and facts.get('monitors', 0) >= 2 and enough)
    if not cfg['enabled']:
        return NATIVE, 'switched off (host.enabled is false)', False
    if facts.get('desktop'):
        # Owner, 23 December 2026: a PC is a thin client alone or a Windows PC with our Windows client. Next to Windows
        # the thin client runs one desk; a TC_DESKS made by an earlier version stays as it is.
        return NATIVE, 'next to Windows: one desk (desks run only on a PC that runs the thin client alone)', False
    if not facts.get('own_disk'):
        return NATIVE, 'the device this start came from is not known', False
    if not facts.get('internal'):
        return NATIVE, (f"started from a stick or USB disk ({facts['own_disk']}): desks run only on a PC installed on "
                        'its own disk'), bool(could)
    if not facts.get('kvm'):
        return NATIVE, 'no virtualization on this PC (/dev/kvm is missing: VT-x/AMD-V off in the firmware, or none)', False
    if not facts.get('qemu'):
        return NATIVE, 'QEMU is not in this image', False
    if not enough:
        return NATIVE, why_not, False
    if facts.get('mem_mb', 0) < facts.get('floor_mb', 1 << 62):
        return NATIVE, (f"{facts.get('mem_mb', 0)} MiB of memory, under the {cfg['min_memory_gb']} GB a host needs "
                        '(host.min_memory_gb)'), False
    if desk_count(cfg, facts.get('monitors', 0)) < 2:
        return NATIVE, (f"one desk only: the graphics drive {facts.get('monitors', 0)} monitor(s) at once, "
                        f"host.desks_max is {cfg['desks_max']}"), False
    # Under host.second_desk_memory_gb a host runs desk 1 alone (owner, 21 December 2026): still a host, so the build
    # VM has its place and added memory brings desk 2 at the next start.
    second = facts.get('second_floor_mb')
    desks = desk_count(cfg, facts.get('monitors', 0), facts.get('mem_mb', 0),
                       second_desk_floor_mb(cfg) if second is None else second)
    if not facts.get('desks_part'):
        free = facts.get('free_bytes')
        if free is None:
            return NATIVE, f'no {DESKS_LABEL} for the desks\' disks, and the disk has no GPT to make one in', False
        if free < DESKS_PART_MB * MIB:
            return NATIVE, (f'no {DESKS_LABEL} for the desks\' disks, and only {free // MIB} MiB free on the disk '
                            f'({DESKS_PART_MB} MiB needed)'), False
    if desks < 2:
        return HOST, (f"desk 1 only: {facts.get('mem_mb', 0)} MiB of memory, under the {cfg['second_desk_memory_gb']} GB "
                      'desk 2 needs (host.second_desk_memory_gb)'), False
    return HOST, f'{desks} desks: every condition holds', False


# ---------- the desks' own disks ----------

def desks_free(disk, sector):
    """The largest free space on the disk (bytes) and where it starts (sector), whole MiB, read only; (None, None)
    when the disk has no whole GPT."""
    try:
        with open(disk, 'rb') as handle:
            handle.seek(sector)
            blob = handle.read(sector)
            head = tcown._header(blob)
            if not head:
                return None, None
            first_usable, last_usable = struct.unpack_from('<QQ', blob, 40)
            handle.seek(head['entries'] * sector)
            table = handle.read(head['count'] * head['entry_size'])
    except OSError:
        return None, None
    used = []
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if len(entry) >= 48 and entry[:16] != b'\0' * 16:
            used.append(struct.unpack_from('<QQ', entry, 32))
    best, best_at, at = 0, None, first_usable
    for start, end in sorted(used) + [(last_usable + 1, last_usable + 1)]:
        if start > at:
            begin = -(-(at * sector) // MIB) * MIB
            stop = (start * sector) // MIB * MIB
            if stop - begin > best:
                best, best_at = stop - begin, begin // sector
        at = max(at, end + 1)
    return best, best_at


def desks_part_mb(cfg, free_bytes):
    """TC_DESKS's size when it is made: the desks' disks (DESKS_PART_MB) and, when the free space holds it too, the
    swap file (host.swap_gb; owner, 21 December 2026: "keep swap at 32gb"), so nothing is repartitioned later; the
    desks' disks alone when it does not."""
    want = DESKS_PART_MB + cfg['swap_gb'] * 1024
    if free_bytes is not None and free_bytes >= want * MIB:
        return want
    return DESKS_PART_MB


def desks_partition_command(disk, start_sector, sector, size_mb=DESKS_PART_MB):
    """sgdisk's line for TC_DESKS: size_mb (desks_part_mb) from start_sector, a Linux data partition named TC_DESKS.
    Only the table changes; no other partition is moved or touched."""
    count = size_mb * MIB // sector
    return ['sgdisk', f'--new=0:{start_sector}:{start_sector + count - 1}', '--typecode=0:8300',
            f'--change-name=0:{DESKS_LABEL}', disk]


def desk_disk_commands(path):
    """The commands that make a desk's own disk (a sparse file): GPT with TC_DATA (ext4) and TC_VAULT (raw, empty: the
    desk makes its vault at its first start, as a new stick does)."""
    total_mb = DESK_DISK_MB
    data_start = MIB
    return [
        ['truncate', '-s', f'{total_mb}M', path],
        ['sgdisk', '-o', '-n', f'1:1M:+{DESK_DATA_MB}M', '-t', '1:8300', '-c', '1:TC_DATA',
         '-n', f'2:0:+{DESK_VAULT_MB}M', '-t', '2:8309', '-c', '2:TC_VAULT', path],
        ['mke2fs', '-q', '-F', '-t', 'ext4', '-L', 'TC_DATA', '-E', f'offset={data_start}', path, f'{DESK_DATA_MB * 1024}k'],
    ]


# ---------- compressed memory and swap (owner, 21 December 2026) ----------

SWAP_FILE = 'swap.img'        # on TC_DESKS, made once (fallocate: no holes)
SWAP_NAME = 'tcswap'          # its encrypted view, /dev/mapper/tcswap, with a new random key at every start
SWAP_MIN_MB = 1024            # a smaller swap file is not made (an old TC_DESKS of 1 GB has no room: zram only)
ZRAM_PRIORITY, SWAP_PRIORITY = 100, 10   # compressed memory is used first, the disk after


def zram_mb(cfg, mem_mb):
    """Compressed memory's size (MiB, before compression): host.zram_percent of the PC's memory; 0: none."""
    return max(0, mem_mb) * cfg['zram_percent'] // 100


def swap_mb(cfg, fs_free_bytes, have_mb=0):
    """The swap file's size on TC_DESKS (MiB): host.swap_gb, or less when TC_DESKS's free space (with a file already
    there, have_mb) cannot hold it and still keep DESKS_PART_MB for the desks' own disks; 0 when under SWAP_MIN_MB or
    host.swap_gb is 0."""
    want = cfg['swap_gb'] * 1024
    room = max(0, fs_free_bytes) // MIB + max(0, have_mb) - DESKS_PART_MB
    size = min(want, room)
    return size if size >= SWAP_MIN_MB else 0


def swap_file_command(path, size_mb):
    """The command that makes the swap file its full size at once (no holes), when it is new or host.swap_gb changed."""
    return ['fallocate', '-l', f'{size_mb}M', path]


def swap_commands(loop):
    """The commands for the encrypted swap, once its file is on a loop device (losetup --find --show): opened with a
    random key read from /dev/urandom (plain dm-crypt: no header, nothing kept), made swap and switched on. Nothing in
    it can be read after power-off: the key was only in memory."""
    return [
        ['cryptsetup', 'open', '--type', 'plain', '--cipher', 'aes-xts-plain64', '--key-size', '512',
         '--key-file', '/dev/urandom', '--keyfile-size', '64', loop, SWAP_NAME],
        ['mkswap', '-q', f'/dev/mapper/{SWAP_NAME}'],
        ['swapon', '-p', str(SWAP_PRIORITY), f'/dev/mapper/{SWAP_NAME}'],
    ]


def zram_commands(device):
    """The commands that make compressed memory swap, after zramctl --find --size gave the device."""
    return [['mkswap', '-q', device], ['swapon', '-p', str(ZRAM_PRIORITY), device]]


def swaps_active(text):
    """The devices /proc/swaps lists (text: its content)."""
    return [line.split()[0] for line in text.splitlines()[1:] if line.strip()]


# ---------- each desk's identity ----------

def desk_ids(secret, desk):
    """What makes desk N its own PC to its system, from this host's secret (kept on TC_DESKS, root only): the VM's
    product UUID, board and system serials, its disk's serial and its network card's address (locally administered).
    The desk's private-network name ends with that address (thinclient-tailnet), and a desk without a TPM binds its
    vault to these IDs, as a PC without a TPM binds it to its own."""
    def part(kind, length):
        return hmac.new(secret, f'desk-{desk}-{kind}'.encode(), hashlib.sha256).hexdigest()[:length]
    mac = '02:' + ':'.join(part('mac', 10)[i:i + 2] for i in range(0, 10, 2))
    return {'uuid': str(uuid.UUID(part('uuid', 32))), 'system_serial': 'TCD' + part('system', 13).upper(),
            'board_serial': 'TCB' + part('board', 13).upper(), 'disk_serial': 'TCV' + part('disk', 13).upper(),
            'mac': mac}


# ---------- the desk VM ----------

def desk_cmdline(host_line, desk, gl, desks=2, short=''):
    """The desk's kernel line: the host's own options (console, locale and the like) without what names how the host
    started, then the desk's: its system is its first disk (read-only), tc_desk tells every service it is desk N and
    tc_desks how many desks the PC runs (the Desk page's user menu names the desk only with two or more). The desk
    enrols by itself, with its own approval code. short (20 December 2026): the host's short number (tcshort.running),
    as tc_short=, which the desk's Desk page shows in its user menu (tc_version)."""
    keep = [w for w in host_line.split() if w.split('=', 1)[0] not in HOST_ONLY_KEYS]
    word = tcshort.kernel_form(short)
    # No live-media-timeout (21 December 2026, "desks start faster"): live-boot does not even look for its medium
    # before that many seconds have passed (find_livefs in its 9990-misc-helpers.sh, Debian 13: "don't start
    # autodetection before timeout has expired"), so the 30 here made every desk wait 30 s before its system ran: the
    # 32 s measured on a desk before its own log began. Without it, live-boot looks at once and again every second,
    # up to 60 s, so a slow /dev/vda is still found.
    return ' '.join(keep + ['boot=live', 'live-media=/dev/vda', 'quiet',
                            f'tc_desk={desk}', f'tc_desks={desks}', f'tc_desk_gl={1 if gl else 0}'] +
                    ([f'tc_short={word}'] if word else []))


def gl_available(dev_dri=DEV_DRI, test=False):
    """Whether desk screens may use the PC's graphics for 3D (virgl): a render node is there and this is not a virtual
    PC's test image. A desk that failed with it starts again without (thinclient-host desk)."""
    if test:
        return False
    try:
        return any(n.startswith('renderD') for n in os.listdir(dev_dri))
    except OSError:
        return False


def localsend_ports(cfg, desks):
    """{"N": port} for desks 1..desks: the PC's port forwarded to desk N's LocalSend (mode.json's localsend_ports,
    which thinclient-localsend reads)."""
    return {str(d): cfg['localsend_port'] + d - 1 for d in range(1, desks + 1)}


def qemu_command(desk, *, mem_mb, cpus, slot_device, kernel, initrd, line, disk, ids, gl, agent, qmp, audio,
                 bt='', qemu=QEMU, console_log='', touchpads=(), localsend_port=0):
    """QEMU for desk N. KVM; its memory with a balloon that gives free memory back; its system read-only (the slot this
    PC runs) and its own disk; virtio graphics shown full screen on the host screen (window title "QEMU (desk-N)", put
    on desk N's monitor by the host screen's rules); virtio keyboard and mouse (the seat's devices are added while it
    runs, input-linux); QEMU's user network (outbound NAT; a firewall rule keeps it off this PC's own services; with
    localsend_port, that one port of the PC forwarded to the desk's LocalSend, which thinclient-localsend's firewall
    opens to the office network only while the desk is announced); a USB
    controller for the seat's Bluetooth, sound, signature tokens and cameras (each passed whole, usb-host); desk 1
    also gets this PC's sound (audio); the desk's channel to the host (virtio-serial, agent), its Bluetooth channel (bt: the PC's controller while the host lends it to this desk,
    tcbt.py) and a control socket (qmp, root only). QEMU drops to the desk's own user once started
    and runs under its seccomp sandbox. Nothing else: -nodefaults leaves out every device not named here (no 9p file
    sharing, SD card, smart card, QXL or sound but desk 1's), VAPIC is off and there is no guest agent. console_log: a virtual PC's test image only (TEST_MARK), the desk's console into
    a file on the host, so a test round reads its log; never on a real thin client (no serial port at all there).
    touchpads: the PC's own touchpads, for the desk that has its
    own keyboard (builtin_touchpads, touchpad_desk)."""
    display = f"gtk,gl={'on' if gl else 'off'},full-screen=on,show-menubar=off,window-close=off,show-cursor=off"
    cmd = [qemu, '-name', f'desk-{desk},process=thinclient-desk-{desk}', '-machine', 'q35,accel=kvm', '-cpu', 'host',
           '-global', 'kvm-apic.vapic=false',   # no VAPIC option ROM (P281; APIC virtualisation does it)
           '-smp', str(cpus), '-m', f'{mem_mb}M', '-nodefaults', '-no-user-config',
           '-uuid', ids['uuid'],
           '-smbios', f"type=1,manufacturer=Unformat,product=Thin client desk {desk},serial={ids['system_serial']}",
           '-smbios', f"type=2,manufacturer=Unformat,serial={ids['board_serial']}",
           '-kernel', kernel, '-initrd', initrd, '-append', line,
           '-drive', f'file={slot_device},format=raw,if=none,id=system,readonly=on,cache=none',
           '-device', 'virtio-blk-pci,drive=system',
           '-drive', f'file={disk},format=raw,if=none,id=data,cache=none,discard=unmap',
           '-device', f"virtio-blk-pci,drive=data,serial={ids['disk_serial']}",
           '-device', 'virtio-vga-gl' if gl else 'virtio-vga',
           '-display', display,
           '-device', 'virtio-keyboard-pci', '-device', 'virtio-mouse-pci',
           '-netdev', 'user,id=net0,ipv6=off' + (
               f',hostfwd=tcp:0.0.0.0:{int(localsend_port)}-:{LOCALSEND_GUEST_PORT}' if localsend_port else ''),
           '-device', f"virtio-net-pci,netdev=net0,mac={ids['mac']}",
           '-device', 'virtio-balloon-pci,free-page-reporting=on,deflate-on-oom=on',
           '-device', 'qemu-xhci,id=usb',
           '-chardev', f'socket,id=agent,path={agent},server=on,wait=off',
           '-device', 'virtio-serial-pci', '-device', f'virtserialport,chardev=agent,name={AGENT_PORT}',
           *(['-chardev', f'socket,id=bt,path={bt},server=on,wait=off',
              '-device', f'virtserialport,chardev=bt,name={BT_PORT}'] if bt else []),
           '-qmp', f'unix:{qmp},server=on,wait=off',
           *touchpad_args(touchpads),
           '-rtc', 'base=utc', '-serial', f'file:{console_log}' if console_log else 'none', '-monitor', 'none',
           '-sandbox', 'on,obsolete=deny,elevateprivileges=allow,spawn=deny',
           '-run-with', f'user={DESK_USER.format(desk)}', '-msg', 'timestamp=on']
    if audio:
        cmd += ['-audiodev', 'alsa,id=sound', '-device', 'ich9-intel-hda', '-device', 'hda-duplex,audiodev=sound']
    return cmd


def slice_properties(desk, mem_mb):
    """The runtime ceilings and protection of desk N's slice: desk 1's memory is protected whole (MemoryLow), desk 2's
    half, the others' not; desk 1's processor and disk weights are the highest."""
    low = {1: mem_mb, 2: mem_mb // 2}.get(desk, 0)
    return [f'CPUWeight={DESK_CPU_WEIGHTS[desk]}', f'IOWeight={DESK_CPU_WEIGHTS[desk]}', f'MemoryLow={low}M']


def firewall_rules(uids):
    """The nftables table while desks run (nft -f -). A desk's traffic leaves as its QEMU user: name lookups to
    systemd-resolved's stub (QEMU's user network asks it), then anything but this PC's own addresses (its local
    services) and the private-network interface. The office network and the internet stay open: a desk prints and
    reaches its company as a thin client does."""
    lines = [f'table inet {TABLE}', f'delete table inet {TABLE}', f'table inet {TABLE} {{',
             '  chain out {', '    type filter hook output priority 0; policy accept;']
    for uid in uids:
        lines.append(f'    meta skuid {int(uid)} jump desk')
    lines += ['  }', '  chain desk {', '    ct state established,related accept',
              '    ip daddr 127.0.0.53 udp dport 53 accept', '    ip daddr 127.0.0.53 tcp dport 53 accept',
              '    fib daddr type local reject with icmpx admin-prohibited',
              '    oifname "tailscale0" reject with icmpx admin-prohibited',
              '    accept', '  }', '}', '']
    return '\n'.join(lines)


# ---------- the host screen ----------

def sway_config(desk_output, modes, test=False, spare=(), spare_kind=SPARE_MEMORY, second_gb=16):
    """The host screen's sway configuration. No input at all (every keyboard and mouse is passed to a desk, and what
    is left must not reach a desk's window), no cursor, no keys. Desk N's window (title "QEMU (desk-N)") goes full
    screen on its own workspace, which lives on desk N's monitor. Each desk has a bar on its monitor, hidden until the
    host shows an agreed text there ("Desk N is starting…", "Desk N could not start…"); it covers the whole monitor
    (overlay) with the text in the middle."""
    lines = ['# P281: the host screen (generated by thinclient-host; never edited by hand). Written with AI assistance.',
             'xwayland disable', 'swaynag_command -', 'default_border none', 'default_floating_border none',
             'focus_on_window_activation none', 'focus_follows_mouse no', 'mouse_warping none',
             'floating_modifier none', 'tiling_drag disable', 'input * events disabled', 'seat * hide_cursor 1',
             'output * scale 1', 'output * bg #000000 solid_color']
    for desk, name in sorted(desk_output.items()):
        lines.append(f'workspace desk{desk} output {name}')
        lines.append(f'for_window [title="^QEMU \\(desk-{desk}\\)"] move container to workspace desk{desk}, '
                     'fullscreen enable')
    for desk, name in sorted(desk_output.items()):
        width, height = modes.get(name) or (1920, 1080)
        lines += ['bar {', f'  id desk{desk}', f'  output {name}', '  mode invisible', '  hidden_state hide',
                  '  modifier none', '  position top', f'  height {height}', '  workspace_buttons no',
                  '  binding_mode_indicator no', '  tray_output none', '  separator_symbol ""',
                  '  font pango:DejaVu Sans 28',
                  f'  status_command /usr/local/sbin/thinclient-host bar {desk} {width}',
                  '  colors {', '    background #000000', '    statusline #ffffff', '    separator #000000', '  }',
                  '}']
    # The hint under the keyboard prompt (TEXT_PRESS_KEY_HINT): a bar's text is one line, so the hint has its own bar,
    # see-through, anchored at the bottom and as high as puts its centred line just under the prompt's.
    for desk, name in sorted(desk_output.items()):
        width, height = modes.get(name) or (1920, 1080)
        lines += ['bar {', f'  id desk{desk}hint', f'  output {name}', '  mode invisible', '  hidden_state hide',
                  '  modifier none', '  position bottom', f'  height {hint_bar_height(desk, width, height)}',
                  '  workspace_buttons no', '  binding_mode_indicator no', '  tray_output none',
                  '  separator_symbol ""', '  font pango:DejaVu Sans 28',
                  f'  status_command /usr/local/sbin/thinclient-host hint {desk} {width}',
                  '  colors {', '    background #00000000', '    statusline #ffffff', '    separator #00000000',
                  '  }', '}']
    # Ports no desk has (spare): across a monitor plugged in there, TEXT_NO_SECOND_DESK on a host held to desk 1 by its
    # memory (spare_kind SPARE_MEMORY, with host.second_desk_memory_gb), TEXT_ALL_DESKS on a host that already runs
    # its most desks (SPARE_FULL). Owner, 22 December 2026 (Table 3, option B).
    if spare:
        width, height = modes.get(spare[0]) or (1920, 1080)
        kind = SPARE_MEMORY if spare_kind == SPARE_MEMORY else SPARE_FULL
        lines += ['bar {', '  id spare', *[f'  output {name}' for name in spare], '  mode overlay',
                  '  hidden_state hide', '  modifier none', '  position top', f'  height {height}',
                  '  workspace_buttons no', '  binding_mode_indicator no', '  tray_output none',
                  '  separator_symbol ""', '  font pango:DejaVu Sans 28',
                  f'  status_command /usr/local/sbin/thinclient-host spare {width} {kind} {int(second_gb)}',
                  '  colors {', '    background #000000', '    statusline #ffffff', '    separator #000000', '  }',
                  '}']
    lines.append('exec /usr/local/sbin/thinclient-host screen-ready')
    return '\n'.join(lines) + '\n'


def shown(state, prompt=''):
    """What desk N's bar shows: its prompt for a keyboard (PRESS_KEY, PLUG_KEYBOARD) over "starting" and a running
    desk; "could not start" over the prompt."""
    return prompt if prompt in (PRESS_KEY, PLUG_KEYBOARD) and state != 'failed' else state


BAR_POINTS_MAX = 28           # the bar's font (sway_config): the size on a wide monitor
BAR_POINTS_MIN = 10           # never smaller, even on a very narrow monitor
BAR_FILL = 0.9                # the text takes at most this share of the monitor's width
BAR_EM_PER_CHAR = 0.6         # DejaVu Sans: a character is at most about 0.6 of the font size wide, on average


def bar_points(text, width):
    """The font size (points, 96 dpi, scale 1) at which one line of text fits across a monitor `width` pixels wide:
    the bar's own 28 on a wide monitor, smaller on a narrow one (owner, 18 December 2026: the desk prompt was cut off
    on narrower screens). A bar line cannot wrap, so the size follows the width instead."""
    px_per_point = 96 / 72
    fit = int(max(1, int(width)) * BAR_FILL / (max(1, len(text)) * BAR_EM_PER_CHAR * px_per_point))
    return max(BAR_POINTS_MIN, min(BAR_POINTS_MAX, fit))


def _pango_escape(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def bar_line(desk, state, width):
    """One status line of desk N's bar (the i3bar protocol): the agreed text for its state (shown()), centred across
    the monitor, at a size that fits the monitor's width (bar_points); nothing while the desk runs, sleeps or is
    off."""
    text = {'starting': TEXT_STARTING, 'failed': TEXT_FAILED, PRESS_KEY: TEXT_PRESS_KEY,
            PLUG_KEYBOARD: TEXT_PLUG_KEYBOARD}.get(state)
    if not text:
        return json.dumps([]) + ','
    text = text.format(n=desk)
    markup = f'<span size="{bar_points(text, width) * 1024}">{_pango_escape(text)}</span>'
    return json.dumps([{'full_text': markup, 'markup': 'pango', 'min_width': max(1, int(width)), 'align': 'center',
                        'separator': False, 'separator_block_width': 0}]) + ','


def spare_text(kind, second_gb=16):
    """The text on a host's monitor that has no desk: TEXT_NO_SECOND_DESK (SPARE_MEMORY, with
    host.second_desk_memory_gb) or TEXT_ALL_DESKS."""
    return TEXT_NO_SECOND_DESK.format(gb=int(second_gb)) if kind == SPARE_MEMORY else TEXT_ALL_DESKS


def spare_line(width, kind=SPARE_MEMORY, second_gb=16):
    """The "spare" bar's status line: spare_text centred, at a size that fits the monitor's width."""
    return centred_line(spare_text(kind, second_gb), width)


def centred_line(text, width):
    """One i3bar status line: text centred across a monitor `width` pixels wide, at a size that fits (bar_points)."""
    markup = f'<span size="{bar_points(text, width) * 1024}">{_pango_escape(text)}</span>'
    return json.dumps([{'full_text': markup, 'markup': 'pango', 'min_width': max(1, int(width)), 'align': 'center',
                        'separator': False, 'separator_block_width': 0}]) + ','


# ---------- a second monitor on a PC that runs one desk directly (owner, 22 December 2026, Table 3) ----------

ONEDESK_BAR = 'onedesk'       # the kiosk's sway bar (sway/config): shown on no output until onedesk_plan adds one
ONEDESK_FILE = 'onedesk.json'  # in the kiosk's own run folder: the width the bar's text is fitted to
ONEDESK_SECONDS = 2.0          # how often the kiosk's outputs are looked at


def onedesk_wanted(info, line):
    """True when this start runs the thin client directly on the PC (not a host, not a desk VM, not an install, remove,
    erase, reset or new-stick start) on its own: a monitor other than the Desk's then shows TEXT_ONE_DESK. info: the mode
    file. Next to Windows (the desktop option, tc_route=desktop) it runs one desk and shows nothing on the other monitors
    (screens table of the next update, 24 December 2026: "runs one desk; ... nothing is shown")."""
    return (info.get('mode', NATIVE) != HOST and cmdline_value(line, 'tc_desk') is None
            and cmdline_value(line, 'tc_mode') is None and cmdline_value(line, 'tc_route') != 'desktop')


def onedesk_plan(sway_outputs, workspaces, added=()):
    """What the kiosk's "onedesk" bar needs now, from sway's get_outputs and get_workspaces: (commands, added, shown,
    width). Every active output but the one holding the Desk's workspace ("desk") is added to the bar, once (sway adds
    outputs to a bar at run time but never removes one); its height is set first, to that monitor's, so the text sits
    in its middle. shown: False when there is no other monitor, or when the Desk's own output was added earlier (its
    monitor was unplugged and plugged back as the only one): the bar is then hidden everywhere, so the text never
    covers the Desk. width: the first other monitor's, for the text's size."""
    active = [o for o in sway_outputs or [] if o.get('active') and o.get('name')]
    desk_out = next((w.get('output') for w in workspaces or [] if w.get('name') == 'desk'), None)
    if desk_out is None and active:
        desk_out = active[0]['name']
    others = [o for o in active if o['name'] != desk_out]
    added = list(added)
    commands = []
    for o in others:
        if o['name'] in added:
            continue
        mode = o.get('current_mode') or {}
        if mode.get('height'):
            commands.append(f"bar {ONEDESK_BAR} height {int(mode['height'])}")
        commands.append(f"bar {ONEDESK_BAR} output {o['name']}")
        added.append(o['name'])
    shown = bool(others) and desk_out not in added
    width = int(((others[0].get('current_mode') or {}).get('width') or 1920) if others else 1920)
    return commands, added, shown, width


def onedesk_line(width):
    """The "onedesk" bar's status line: TEXT_ONE_DESK centred, at a size that fits."""
    return centred_line(TEXT_ONE_DESK, width)


def hint_bar_height(desk, width, height):
    """The hint bar's height: anchored at the bottom of a monitor `height` pixels high, its line (centred in it) sits
    HINT_LINE_GAP line heights below the prompt's line (centred on the whole monitor), at the prompt's size."""
    line_px = bar_points(TEXT_PRESS_KEY.format(n=desk), width) * 96 / 72
    return max(1, int(height) - 2 * int(round(HINT_LINE_GAP * line_px)))


def hint_line(desk, hint, width):
    """One status line of desk N's hint bar: TEXT_PRESS_KEY_HINT at the prompt's size while `hint`, else nothing."""
    if not hint:
        return json.dumps([]) + ','
    points = bar_points(TEXT_PRESS_KEY.format(n=desk), width)
    markup = f'<span size="{points * 1024}">{_pango_escape(TEXT_PRESS_KEY_HINT)}</span>'
    return json.dumps([{'full_text': markup, 'markup': 'pango', 'min_width': max(1, int(width)), 'align': 'center',
                        'separator': False, 'separator_block_width': 0}]) + ','


def hint_wanted(prompt, state, joined):
    """Whether desk N's hint shows: under "press any key" (not over "could not start"), only on a desk that has not
    joined its private network yet (it shows its approval code once it has its keyboard)."""
    return shown(state, prompt) == PRESS_KEY and not joined


def bar_text(line):
    """The words a bar line shows (its markup taken off)."""
    blocks = json.loads(line.rstrip(','))
    if not blocks:
        return ''
    plain = re.sub(r'<[^>]+>', '', blocks[0]['full_text'])
    return plain.replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')


def bar_shown(state):
    return state in ('starting', 'failed', PRESS_KEY, PLUG_KEYBOARD)


# ---------- seats: keyboards, mice, Bluetooth, sound ----------

KEY_A, KEY_Z, KEY_ENTER, BTN_LEFT = 30, 44, 28, 0x110
EV_KEY, EV_REL = 1, 2
REL_X, REL_Y = 0, 1
ABS_MT_POSITION_X = 0x35
PORT = re.compile(r'^\d+-\d+(\.\d+)*$')


def usb_port(path):
    """The USB port path ('1-2.3') of a device under /sys/devices, '' when it is not on USB (a laptop's own keyboard)."""
    found = ''
    for part in path.split('/'):
        if PORT.match(part):
            found = part
    return found


def input_devices(sys_input=SYS_INPUT):
    """The keyboards and mice: [{'event': 'event5', 'kind': 'keyboard'|'mouse', 'usb': '1-2.3', 'name'}]. A touch
    screen, a power button or a lid switch is not one: they stay with the host (and do nothing there). Nor is a
    touchpad: the PC's own touchpad goes whole to the desk with its own keyboard (builtin_touchpads)."""
    out = []
    try:
        names = sorted(os.listdir(sys_input), key=_natural)
    except OSError:
        return out
    for name in names:
        if not re.fullmatch(r'event\d+', name):
            continue
        base = os.path.join(sys_input, name, 'device')
        caps = os.path.join(base, 'capabilities')
        try:
            ev, key = _bits(_read(os.path.join(caps, 'ev'), '0')), _bits(_read(os.path.join(caps, 'key'), '0'))
            rel, absolute = _bits(_read(os.path.join(caps, 'rel'), '0')), _bits(_read(os.path.join(caps, 'abs'), '0'))
        except ValueError:
            continue
        kind = ''
        if ev >> EV_KEY & 1 and all(key >> k & 1 for k in (KEY_A, KEY_Z, KEY_ENTER)):
            kind = 'keyboard'
        elif ev >> EV_REL & 1 and rel >> REL_X & 1 and rel >> REL_Y & 1 and key >> BTN_LEFT & 1 \
                and not absolute >> ABS_MT_POSITION_X & 1:
            kind = 'mouse'
        if not kind:
            continue
        out.append({'event': name, 'kind': kind, 'usb': usb_port(os.path.realpath(base)),
                    'name': _read(os.path.join(base, 'name'))[:80]})
    return out


INPUT_PROP_POINTER, INPUT_PROP_DIRECT = 0, 1   # a touchpad (moves a pointer) / a touch screen (touched where shown)
BTN_TOOL_FINGER = 0x145


def builtin_touchpads(sys_input=SYS_INPUT):
    """The PC's own touchpads (owner, 21 December 2026: "on lenovo v15 trackpad isn't working"): ['event4', ...], each
    a multi-touch pointer device (INPUT_PROP_POINTER, not a touch screen) that is not on USB (a laptop's touchpad is on
    I2C or PS/2). input_devices leaves them out: QEMU's input-linux passes only keys and relative motion, so a touchpad
    goes whole to the desk that has the PC's own keyboard, as a virtio input device (touchpad_args), and that desk's
    own touchpad settings (P247: tap, scroll) apply to it."""
    out = []
    try:
        names = sorted(os.listdir(sys_input), key=_natural)
    except OSError:
        return out
    for name in names:
        if not re.fullmatch(r'event\d+', name):
            continue
        base = os.path.join(sys_input, name, 'device')
        caps = os.path.join(base, 'capabilities')
        try:
            absolute, key = _bits(_read(os.path.join(caps, 'abs'), '0')), _bits(_read(os.path.join(caps, 'key'), '0'))
            props = _bits(_read(os.path.join(base, 'properties'), '0'))
        except ValueError:
            continue
        if not (absolute >> ABS_MT_POSITION_X & 1 and key >> BTN_TOOL_FINGER & 1):
            continue
        if not props >> INPUT_PROP_POINTER & 1 or props >> INPUT_PROP_DIRECT & 1:
            continue
        if usb_port(os.path.realpath(base)):
            continue
        out.append(name)
    return out


def touchpad_desk(seats, devices):
    """The desk that has the PC's own keyboard (one not on USB), where its touchpad goes; desk 1 when none is bound
    (assign_seats gives the PC's own keyboard to desk 1)."""
    for dev in devices:
        if dev['kind'] == 'keyboard' and not dev['usb'] and device_key(dev) in seats:
            return seats[device_key(dev)]
    return 1


def touchpad_args(events):
    """QEMU's devices that pass the PC's own touchpads whole to a desk (virtio-input-host: the desk sees the touchpad
    as it is, with its fingers and buttons, and the host no longer does)."""
    out = []
    for event in events:
        out += ['-device', f'virtio-input-host-pci,evdev=/dev/input/{event}']
    return out


NETWORK_CLASSES = ('02', '0a')   # USB communications and CDC data: network adapters (USB Ethernet, modems)


def usb_stays_with_pc(interfaces):
    """True when a USB device must stay with the PC and is never passed to a desk (owner's PCs, 18 December 2026: one
    TP-Link dongle per PC for both Wi-Fi and Bluetooth, such as 0bda:c820; passing it whole would take the PC's Wi-Fi,
    and with it every desk's network, which goes through the PC). interfaces: [(class, subclass, protocol, has_net)].
    It stays when any interface is a network one: one the kernel bound to a network device (a net/ child: the PC may be
    using it right now), a communications or CDC data one, a wireless-controller one that is not Bluetooth (such as
    RNDIS), or a vendor-specific one beside Bluetooth (a Wi-Fi + Bluetooth combo whose Wi-Fi driver is not loaded)."""
    bluetooth = any((c, sc, pr) == ('e0', '01', '01') for c, sc, pr, _net in interfaces)
    for klass, sub, proto, has_net in interfaces:
        if has_net or klass in NETWORK_CLASSES:
            return True
        if klass == 'e0' and (sub, proto) != ('01', '01'):
            return True
        if klass == 'ff' and bluetooth:
            return True
    return False


def usb_devices(sys_usb=SYS_USB):
    """USB Bluetooth adapters, USB sound, signature tokens (P309) and USB cameras that may go to a desk: [{'usb':
    '1-2.3', 'kind': 'bluetooth'|'sound'|'token'|'camera', 'bus', 'addr', 'fixed'}]. A camera (any video interface,
    class 0e) is one entry of kind 'camera', also when it has a microphone (audio interfaces): QEMU passes the device
    whole, microphone included, so it is never listed twice and never split between two desks (27 December 2026).
    Never listed, so never passed: a device with any network interface (usb_stays_with_pc: a Wi-Fi + Bluetooth dongle,
    a USB Ethernet adapter), the PC's own built-in Bluetooth (a fixed port), and a device with any interface the USB
    block blocks or that is not sound, HID, smart card, video or Bluetooth (P309, tcusb.desk_may_take). A desk gets
    Bluetooth only from a separate Bluetooth-only USB adapter on its seat."""
    out = []
    try:
        names = sorted(os.listdir(sys_usb), key=_natural)
    except OSError:
        return out
    usb_cfg = tcusb.config()
    for name in names:
        if not PORT.match(name):
            continue
        base = os.path.join(sys_usb, name)
        interfaces, authorized, inputs, hidraws = [], [], [], []
        for entry in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if not entry.startswith(name + ':'):
                continue
            here = os.path.join(base, entry)
            interfaces.append((_read(os.path.join(here, 'bInterfaceClass')).lower(),
                               _read(os.path.join(here, 'bInterfaceSubClass')).lower(),
                               _read(os.path.join(here, 'bInterfaceProtocol')).lower(),
                               os.path.isdir(os.path.join(here, 'net'))))
            authorized.append(_read(os.path.join(here, 'authorized'), '1'))
            hid = [d for d in sorted(os.listdir(here)) if os.path.isdir(os.path.join(here, d))]
            inputs += [d for d in hid if os.path.isdir(os.path.join(here, d, 'input'))]
            hidraws += [d for d in hid if os.path.isdir(os.path.join(here, d, 'hidraw'))]
            if os.path.basename(os.path.realpath(os.path.join(here, 'driver'))) == 'usbfs':
                hidraws.append('usbfs')   # a desk's QEMU holds it now: its HID raw device is in the desk
        if not interfaces or usb_stays_with_pc(interfaces):
            continue
        # P309: a device goes to a desk whole only when every interface is sound, HID or Bluetooth and none was blocked
        # here (a headset with a storage or vendor interface, a phone, a stick never reach a desk; the desk VM runs the
        # same USB rule besides).
        # P309 (owner, 20 December 2026: "let digital signature keys (usb) work"): a signature token (smart card 0b, or
        # vendor-specific when its ID is in usb.allow_ids) goes to a desk like a headset.
        usb_id = f"{_read(os.path.join(base, 'idVendor')).lower()}:{_read(os.path.join(base, 'idProduct')).lower()}"
        token_id = usb_id in usb_cfg.get('allow_ids', ())
        if not tcusb.desk_may_take([i[0] for i in interfaces], authorized, vendor_ok=token_id):
            continue
        fixed = _read(os.path.join(base, 'removable')) == 'fixed'
        kinds = set()
        for klass, sub, proto, _net in interfaces:
            if (klass, sub, proto) == ('e0', '01', '01') and not fixed:
                kinds.add('bluetooth')
            elif klass == '01':
                kinds.add('sound')
            elif klass == '0b' or (klass == 'ff' and token_id):
                kinds.add('token')
            elif klass == '0e':
                kinds.add('camera')
        if 'camera' in kinds:
            kinds = {'camera'}        # passed whole with its microphone: one device, one desk
        # A HID-only token (a FIDO key, a signature token that shows as HID) has HID raw devices and no keyboard or
        # mouse (no input device): it goes whole. A device with a keyboard or mouse part (a YubiKey's typing part) goes
        # through its input devices only, as every keyboard does, so its token part stays with the PC.
        if not kinds and hidraws and not inputs and all(i[0] == '03' for i in interfaces):
            kinds.add('token')
        for kind in sorted(kinds):
            bus, addr = _read(os.path.join(base, 'busnum')), _read(os.path.join(base, 'devnum'))
            if bus.isdigit() and addr.isdigit():
                out.append({'usb': name, 'kind': kind, 'bus': int(bus), 'addr': int(addr), 'fixed': fixed})
    return out


def group_of(port):
    """The seat group of a USB port: the hub it is behind ('1-2' for '1-2.3'), else its own port (a receiver that is
    both a keyboard and a mouse is one group); '' (not USB) stays with desk 1."""
    if not port:
        return ''
    return port.rsplit('.', 1)[0] if '.' in port else port


def device_key(item):
    return f"{item['kind']}|{item['usb']}|{item.get('name', '')}"


def pinned_desk(port, pins, desks):
    """The desk a USB port is pinned to (host.seats' {"desk", "usb"}: the port itself or a hub it is behind; the
    longest match wins), None when none is."""
    best, best_len = None, -1
    for pin in pins:
        prefix = pin.get('usb')
        if not prefix or pin['desk'] > desks or not port:
            continue
        if (port == prefix or port.startswith(prefix + '.')) and len(prefix) > best_len:
            best, best_len = pin['desk'], len(prefix)
    return best


def assign_seats(devices, desks, pins=(), previous=None, builtin_seat=False):
    """{device_key: desk} for keyboards, mice, Bluetooth adapters, USB sound, tokens and cameras (owner, 18 December
    2026: keyboards are bound to desks by a key press, not by the order they are plugged in). In order:
      1. a pin (host.seats) always wins;
      2. a device keeps the desk it was bound to while it stays plugged in (previous: a key press bound it, see
         Host.bind; unplugging frees it);
      3. devices not on USB, the PC's own Bluetooth and the PC's own camera (a built-in one on a fixed USB port, such
         as a laptop's) go to desk 1 (a laptop's own keyboard is desk 1's seat; a desktop's PS/2 keyboard and mouse,
         often shown though nothing is plugged in, do not count as a seat);
      4. a hub or receiver with a bound member brings its other devices to that desk;
      5. desk 1 binds by itself when it has no keyboard and exactly one keyboard group (a hub, a receiver or a loose
         keyboard) is plugged in, so a one-monitor host and a first start need no key press;
      6. a loose mouse, Bluetooth adapter, sound device or camera (not beside a keyboard) goes to the first desk that
         has a keyboard and none of its kind (desk 1 counts as having the PC's own sound).
    Every other keyboard stays free (not in the result) until a key on it binds it to the desk that asks."""
    previous = previous or {}
    out = {}
    order = sorted(devices, key=lambda d: (_natural(d['usb']), d['kind'], d.get('name', '')))
    for dev in order:
        key = device_key(dev)
        pin = pinned_desk(dev['usb'], pins, desks)
        if pin:
            out[key] = pin
        elif key in previous and 1 <= previous[key] <= desks:
            out[key] = previous[key]
        elif not dev['usb'] or (dev['kind'] in ('bluetooth', 'camera') and dev.get('fixed')):
            out[key] = 1

    groups = {}
    for dev in order:
        if dev['usb']:
            groups.setdefault(group_of(dev['usb']), []).append(dev)

    def follow():
        for _group, members in sorted(groups.items(), key=lambda g: _natural(g[0])):
            taken = {out[device_key(d)] for d in members if device_key(d) in out}
            if taken:
                desk = min(taken)
                for dev in members:
                    out.setdefault(device_key(dev), desk)

    follow()
    keyboard_groups = [g for g, members in groups.items() if any(d['kind'] == 'keyboard' for d in members)]
    if 1 not in keyboard_desks(out, devices, builtin_seat) and len(keyboard_groups) == 1:
        members = groups[keyboard_groups[0]]
        if not any(device_key(d) in out for d in members):
            for dev in members:
                out[device_key(dev)] = 1
    follow()

    def kinds_of(desk):
        have = {d['kind'] for d in devices if out.get(device_key(d)) == desk and (d['usb'] or builtin_seat)}
        if desk == 1:
            have.add('sound')
        return have

    with_keyboard = sorted(keyboard_desks(out, devices, builtin_seat))
    for dev in order:
        key = device_key(dev)
        if key in out or dev['kind'] == 'keyboard' or group_of(dev['usb']) in keyboard_groups:
            continue                  # a device beside a free keyboard waits for that keyboard's key press
        free = [n for n in with_keyboard if dev['kind'] not in kinds_of(n)]
        if free:
            out[key] = free[0]
    return out


def keyboard_desks(seats, devices, builtin_seat=False):
    """The desks that have a keyboard (a USB one bound to them, or a laptop's own keyboard on desk 1)."""
    return {seats[device_key(d)] for d in devices
            if d['kind'] == 'keyboard' and device_key(d) in seats and (d['usb'] or builtin_seat)}


def free_keyboards(seats, devices):
    """USB keyboards bound to no desk yet: a key on one binds it to the desk that asks."""
    return [d for d in devices if d['kind'] == 'keyboard' and d['usb'] and device_key(d) not in seats]


def asking_desk(seats, devices, active, builtin_seat=False):
    """The desk whose screen asks for a keyboard, or None: the lowest-numbered desk among active (running, its monitor
    connected) that has no keyboard. One desk asks at a time, so a key press binds to the screen that shows the
    question; the next desk asks once it is bound."""
    have = keyboard_desks(seats, devices, builtin_seat)
    for desk in sorted(active):
        if desk not in have:
            return desk
    return None


def prompt_for(seats, devices):
    """The asking desk's prompt: PRESS_KEY when a free keyboard is plugged in, else PLUG_KEYBOARD."""
    return PRESS_KEY if free_keyboards(seats, devices) else PLUG_KEYBOARD


# ---------- the channel between a desk and the host ----------

def parse_agent_line(line, desk):
    """One message from desk N, as (kind, value) or None when it is not one the host takes: its version (hello), that
    its first page is up (ready), that it is shutting down by itself (stopping), that its sign-in page wants the PC's
    Bluetooth or is done with it (bluetooth: want, done), that it needs the PC's enrolment (enrol: want; P295) or the
    PC's node name (pcname: want), whether it has joined (joined: true) or shows its approval code (joined: false),
    whether someone is signed in on it (signed_in: true, false; P198), its signed-in person's Switch off
    (switch-off: ask, go; P198) and that it takes phones' numbers now (phone: listen; P422). Nothing else: the host has
    its own settings and update address."""
    if len(line) > AGENT_LINE_MAX:
        return None
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    if not isinstance(msg, dict) or len(msg) != 1:
        return None
    kind, value = next(iter(msg.items()))
    if kind == 'ready' and value is True:
        return 'ready', True
    if kind == 'stopping' and value is True:     # the desk is shutting down by itself (P251: idle at its sign-in page)
        return 'stopping', True
    if kind == 'bluetooth' and value in BLUETOOTH_ASKS:
        return 'bluetooth', value
    if kind in DESK_ASKS and value == 'want':     # the PC's enrolment (P295), or the PC's node name for the desk's
        return kind, 'want'
    if kind == 'joined' and isinstance(value, bool):   # the desk has joined its private network, or waits for a code
        return 'joined', value
    if kind == 'signed_in' and isinstance(value, bool):   # P198: someone is signed in on the desk, or nobody
        return 'signed_in', value
    if kind == 'switch-off' and value in SWITCH_OFF_ASKS:   # P198: its signed-in person chose Switch off
        return 'switch-off', value
    if kind == 'phone' and value == 'listen':     # P422: nobody signed in there, or locked, and the way is on
        return 'phone', 'listen'
    if kind == 'hello' and isinstance(value, dict):
        version = value.get('version')
        return 'hello', version if isinstance(version, str) and len(version) <= 64 else ''
    return None


def agent_message(kind, value):
    return (json.dumps({kind: value}, separators=(',', ':')) + '\n').encode('utf-8')


def switch_off_answer(desk, want, signed_in, busy=None):
    """P198: the host's answer to desk N's "Switch off". want: each desk's wanted state ('run', 'paused', 'asleep',
    'off'); signed_in: what each desk last said ({desk: bool}; missing = not said since its start); busy: None, 'busy'
    or 'kept-on' (tcpower.busy_reason on the host). Another running or paused desk with someone signed in refuses;
    one that has not said yet makes the answer "failed" (not known: try again); asleep and stopped desks have nobody."""
    others = [d for d, state in want.items() if d != desk and state in ('run', 'paused')]
    if any(signed_in.get(d) is True for d in others):
        return 'other-desk-signed-in'
    if any(not isinstance(signed_in.get(d), bool) for d in others):
        return 'failed'
    if busy in ('busy', 'kept-on'):
        return busy
    return 'ok'


# ---------- QEMU's control socket ----------

class QMP:
    """A small QMP client: one command at a time over QEMU's control socket (root only)."""

    def __init__(self, path, timeout=10.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.buf = b''
        self._read()                      # the greeting
        self.command('qmp_capabilities')

    def _read(self):
        while b'\n' not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError(errno.ECONNRESET, 'QEMU closed its control socket')
            self.buf += chunk
        line, self.buf = self.buf.split(b'\n', 1)
        return json.loads(line)

    def command(self, name, **arguments):
        msg = {'execute': name}
        if arguments:
            msg['arguments'] = arguments
        self.sock.sendall(json.dumps(msg).encode() + b'\n')
        while True:
            reply = self._read()
            if 'event' in reply:
                continue
            if 'error' in reply:
                raise RuntimeError(f"{name}: {reply['error'].get('desc', reply['error'])}")
            return reply.get('return')

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def input_object(desk, dev):
    """QMP object-add arguments that pass one keyboard or mouse to desk N's VM, whole (the VM grabs it)."""
    return {'qom-type': 'input-linux', 'id': object_id(dev), 'evdev': f"/dev/input/{dev['event']}",
            'grab_all': False, 'repeat': dev['kind'] == 'keyboard', 'grab-toggle': GRAB_TOGGLE}


def usb_device(dev):
    """QMP device_add arguments that pass one USB Bluetooth adapter, sound device, signature token or camera to a
    desk's VM, whole (QEMU takes it from the PC's own driver, so the PC can no longer open it while the desk has it)."""
    bus, port = dev['usb'].split('-', 1)
    return {'driver': 'usb-host', 'id': object_id(dev), 'bus': 'usb.0', 'hostbus': int(bus), 'hostport': port}


def object_id(dev):
    return 'tc-' + re.sub(r'[^A-Za-z0-9]', '-', f"{dev['kind']}-{dev['usb'] or dev.get('event', '')}")[:60]


# ---------- the support report ----------

def report(mode, reason, facts, cfg, desks=None, states=None, seats=None, outputs_by_desk=None, mem_mb_desk=0,
           bluetooth='', swaps='', touchpads=()):
    """The "Desks (P281)" section of the support report: plain lines, no screen text. swaps: what the PC swaps to
    (compressed memory, the encrypted swap file); touchpads: the PC's own touchpads and their desk."""
    lines = [f'mode: {mode} ({reason})',
             f"switched on: {'yes' if cfg['enabled'] else 'no (host.enabled is false)'}",
             f"virtualization (/dev/kvm): {'present' if facts.get('kvm') else 'missing'}",
             f"memory: {facts.get('mem_mb', 0)} MiB (host needs {facts.get('floor_mb', 0)} MiB: host.min_memory_gb "
             f"{cfg['min_memory_gb']}; desk 2 needs {facts.get('second_floor_mb', 0)} MiB: "
             f"host.second_desk_memory_gb {cfg['second_desk_memory_gb']})",
             f"monitors the graphics drive at once: {facts.get('monitors', 0)}; host.desks_max {cfg['desks_max']}",
             f"started from: {facts.get('own_disk') or '(not known)'}"
             f"{' (this PC' + chr(39) + 's own disk)' if facts.get('internal') else ''}"]
    if mode == HOST:
        lines.append(f'desks: {desks}, {mem_mb_desk} MiB each at most (gives unused memory back)')
        for desk in range(1, (desks or 0) + 1):
            out = (outputs_by_desk or {}).get(desk, '')
            held = sorted(k for k, d in (seats or {}).items() if d == desk)
            lines.append(f"desk {desk}: {(states or {}).get(desk, 'off')}; monitor {out or '(none)'}; "
                         f"devices: {', '.join(held) or 'none'}")
        if bluetooth:
            lines.append(f'Bluetooth (shared, host.bluetooth_hold_seconds {cfg.get("bluetooth_hold_seconds")}): {bluetooth}')
        lines.append(f"swap (host.zram_percent {cfg['zram_percent']}, host.swap_gb {cfg['swap_gb']}): "
                     f"{swaps or 'none'}")
        if touchpads:
            lines.append('the PC\'s own touchpad: ' + ', '.join(touchpads))
    return '\n'.join(lines)


def slices_text(cgroup='/sys/fs/cgroup'):
    """The priorities as the kernel holds them (cgroup v2): each desk slice's cpu.weight, io.weight and memory.low."""
    out = []
    # systemd nests slices by the dashes in their names: thinclient.slice/thinclient-host.slice/thinclient-host-desk1.slice
    parent = 'thinclient.slice/' + SLICE
    names = [parent + '/' + DESK_SLICE.format(n) for n in range(1, DESKS_LIMIT + 1)]
    for name in names:
        base = os.path.join(cgroup, name)
        if not os.path.isdir(base):
            continue
        values = {k: _read(os.path.join(base, k), '?').split('\n')[0].replace('default ', '')
                  for k in ('cpu.weight', 'io.weight', 'memory.low')}
        out.append(f"slice {name.split('/')[-1]}: cpu.weight {values['cpu.weight']}, io.weight "
                   f"{values['io.weight']}, memory.low {values['memory.low']}")
    return '\n'.join(out) or 'slices: none active'


def write_json(path, value, mode=0o644):
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(value, handle, indent=2)
        handle.write('\n')
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def now():
    return time.monotonic()
