"""The build VM on a thin client (P279; owner, 16 December 2026: "i want the vm to run even in thinclient session ...
this way the admin can make use of total fleet of thinclients for build purposes when needed"; "anytime with low
priority"; "you add this vm into image we're pushing to night"; then "set switchon as default. admin is the only person
using this anyway. setup strict mechanism only admin can access it. also setup that if not under use, the vm will not
hold the resources. all of it goes to thinclient").

On by default (builds.enabled), but nothing is held until the admin uses it. At every start and every change of the
signed settings, thinclient-buildvm check decides (decide), in this order:

  1. the settings are on for this thin client (builds.enabled, builds.machines, builds.skip_machines);
  1a. never on a laptop (owner, 21 December 2026: "buildvm not available on laptops"): the firmware's chassis type
     (DMI; portable, laptop, notebook, convertible and the like: LAPTOP_CHASSIS) refuses it;
  1b. never next to Windows (owner, 23 December 2026: "its either a lone_TC or a windows client (WC)", and the build
     VM next to Windows dropped): a PC that runs the thin client alone needs no choice (owner, 21 December 2026: "its
     default on TC only systems subject to processor /memory compatibility"). A TC_BUILD that an earlier version made
     next to Windows stays as it is (the room taken from Windows stays; nothing is shown); the code as it was is kept at
     the tag archive/tc-next-to-windows-20261223;
  2. the thin client started from this PC's own disk (an erase-installed disk), never from a stick or another USB disk
     (P274's own-device lookup: tcown.own_disk);
  3. the PC has virtualization (/dev/kvm) and QEMU is in the image;
  4. its disk, a partition of our own named TC_BUILD on that same disk, is there and at least builds.disk_gb big. When
     it is missing and every other condition but the VM's system holds (5 included), thinclient-buildvm check makes it
     (plan_partition): exactly builds.disk_gb, in the disk's largest
     free space only (a GPT disk; P266's "Remove Windows" frees Windows' space), with no other partition moved, resized
     or written. Without enough free space the report says how much there is;
  5. at least one admin SSH key is in the signed settings (admin.ssh_keys, P287: the same keys as the admins' SSH into
     the thin client), and the capped share leaves the VM at least MIN_GUEST_MB of memory;
  6. the VM's own system (kernel, initrd, system disk) is on TC_BUILD. When 1 to 5 hold and it is missing or older than
     the published one, thinclient-buildvm fetch downloads it once from our update server: builder/latest.json signed by
     the same key as the thin client's own updates (gpgv with the built-in keyring), every file checked by its SHA-256
     (builder_list_ok, image_info).

Otherwise the reason goes to the journal and the support report, never to the screen, and nothing listens.

The VM joins the private network as its own machine (tag:builder; never with the thin client's identity) with a
single-use key the admin hands over by SSH (thinclient-buildvm join, the key on standard input; never in the signed
settings, which every thin client fetches, and never on a command line or in the journal). The key waits on TC_BUILD
(root only) until the VM's next start, goes to the VM once (fw_cfg) and is deleted from the thin client as soon as QEMU
has read it. The VM keeps its node state on its own data disk, so it joins once.

When every condition holds, only a socket listens: port PORT on the private-network interface (tailscale0) only, never
on the office network or this machine's own addresses. The private network's rules let only the admin's build machines
(tag:admin-builder) and the administrators reach it; once joined, the VM itself is reachable on its SSH port from the
admin's build machines only (tag:admin-builder -> tag:builder:22). A connection starts the VM (socket activation) and is passed to the
VM's SSH; the VM takes only the admin's keys (no passwords, no root). Every start, stop and connection's source address
goes to the journal (never what passes). After builds.idle_stop_minutes with no connection and no work (the VM's own
processor use), the VM shuts down cleanly and all its memory and processor time go back to the thin client; while it
runs, an idle VM gives free memory back too (virtio-balloon free page reporting).

While it runs, the person at the PC still comes first: the lowest processor weight (CPUWeight=idle, nice 19, idle I/O),
at most builds.cpu_percent of the processor threads (CPUQuota) and builds.memory_percent of the memory (MemoryMax, no
swap and no zram: MemorySwapMax=0, owner, 21 December 2026); the VM is the first thing the kernel ends when memory runs
out. Its memory follows sign-in (owner, 21 December 2026): while nobody is signed in, its ceiling is the PC's memory
less builds.host_reserve_mb (what the PC and its sign-in page use); when someone signs in, it gives memory back
(virtio-balloon) down to builds.memory_percent within builds.give_back_minutes, or it is stopped; it is stopped at once
when the person signs in while it is working (mid-build). With desks (P281) running, or when the sign-in state cannot be
read, it keeps builds.memory_percent (memory_step). The service sits in tcbuildvm.slice, a
top-level slice with the idle weight, so it is last against the kiosk, the PC's services and P281's desks alike. The VM is a separate machine: no folder shared
with the kiosk, QEMU's user network (outbound only), its connections leave as the user tcbuild, which a firewall rule
keeps off this machine, the office networks and the private network; its SSH port on this machine's loopback is open
to the proxy's user (tcbuildproxy) only; its control socket and keys are root's. The idle power-off (P251) waits while
the VM runs (tcpower.BUSY_UNITS); the monitor still goes off.

Used by thinclient-buildvm. Written with AI assistance (Claude Code).
"""
import hashlib
import json
import os
import re
import struct

import tcown
import tcsettings
import tcweb

UNIT = 'thinclient-buildvm.service'
SOCKET_UNIT = 'thinclient-buildvm-proxy.socket'
PROXY_UNITS = 'thinclient-buildvm-proxy@*.service'
MIB = 1024 * 1024
RUN = os.environ.get('THINCLIENT_BUILDVM_RUN', '/run/thinclient/buildvm')   # root only (0700)
STATUS_FILE = os.path.join(RUN, 'status.json')
IDLE_FILE = os.path.join(RUN, 'idle.json')
KEYS_FILE = os.path.join(RUN, 'authorized_keys')
QMP_SOCKET = os.path.join(RUN, 'qmp.sock')
SLICE = 'tcbuildvm.slice'   # top level, idle weight: after the kiosk, the PC's services and every desk (P281)
CGROUP = os.environ.get('THINCLIENT_BUILDVM_CGROUP', '/sys/fs/cgroup/tcbuildvm.slice/thinclient-buildvm.service')
PORT = 2222                # the admin's way in: on the private-network interface only (thinclient-buildvm-proxy.socket)
SSH_PORT = 22220           # QEMU's forward to the VM's SSH, on this machine's loopback; the proxy's user only
INTERFACE = 'tailscale0'
FW_CFG_KEYS = 'opt/in.unformat.builder/authorized_keys'   # the VM's image reads the admin's keys from here
FW_CFG_HOSTNAME = 'opt/in.unformat.builder/hostname'      # its private-network name (builder-1a2b3c)
FW_CFG_JOIN = 'opt/in.unformat.builder/join'              # only while a join is pending: {"login_server", "key"}
HOSTNAME_FILE = os.path.join(RUN, 'hostname')
JOIN_RUN_FILE = os.path.join(RUN, 'join.json')            # the key's one trip to the VM; deleted once QEMU read it
JOIN_FILE = 'join.json'    # on TC_BUILD (root only, 0600): the key handed over by the admin, until the VM's next start
CONSOLE_FILE = os.path.join(RUN, 'console.log')           # the VM's serial console (its boot messages), root only
BOOT_WAIT_SECONDS = 240    # how long a connection waits for the VM's SSH after a start
# The VM uses more than this share of one thread: it is working (not idle). An idle VM's own upkeep (timers, its
# services) measured about 10 % in a virtual PC (18 December 2026; 10 % never stopped it); a build uses a whole thread or
# more.
BUSY_PERCENT = 30
MOUNT = os.path.join(RUN, 'disk')       # TC_BUILD, in the service's own mount namespace only (PrivateMounts)
KVM = os.environ.get('THINCLIENT_KVM', '/dev/kvm')
QEMU = os.environ.get('THINCLIENT_QEMU', '/usr/bin/qemu-system-x86_64')
SYS_NET = os.environ.get('THINCLIENT_SYS_NET', '/sys/class/net')
MEMINFO = os.environ.get('THINCLIENT_MEMINFO', '/proc/meminfo')
TAILNET_CONF = os.environ.get('THINCLIENT_TAILNET_CONF', '/etc/thinclient/tailnet.json')
PART = 'TC_BUILD'          # the VM's disk: a partition of our own on the PC's own disk
IMAGE_INFO = 'image.json'  # on TC_BUILD: {"version": V}: the folder V holds the checked files of that version
IMAGE_FILES = ('vmlinuz', 'initrd.img', 'system.qcow2')   # the VM's kernel, initrd and system disk (direct kernel boot)
VERSION = re.compile(r'^[0-9]{8}-[0-9A-Za-z][0-9A-Za-z.-]{0,40}$')   # 20261218-1a2b3c4, as the thin client's own
LIST_PATH = 'builder'      # at the update address: builder/latest.json(.sig) and builder/<version>/<file>
LIST_NAMES = ('latest.json', 'latest.json.sig')
MAX_FILE_BYTES = {'vmlinuz': 64 * MIB, 'initrd.img': 256 * MIB, 'system.qcow2': 8 * 1024 * MIB}
INCOMING = '.incoming'     # a download in progress, on TC_BUILD
DATA_FILE = 'data.img'     # the VM's own data disk on TC_BUILD (sparse): its home, SSH host keys, node state, caches
SYSTEM_RESERVE_GB = 20     # TC_BUILD keeps this much for two system versions (the one in use and the next)
MIN_DATA_GB = 10
KERNEL_ARGS = 'root=/dev/vda rw console=ttyS0 panic=10'
JOIN_KEY = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{15,199}$')   # a Headscale (or Tailscale) single-use pre-auth key
PART_TYPE = '8300'         # Linux filesystem
USER = 'tcbuild'           # QEMU runs as this user once started (-run-with user=); its sockets are the VM's traffic
PROXY_USER = 'tcbuildproxy'   # the connection proxy (thinclient-buildvm-proxy@.service)
TABLE = 'thinclient_buildvm'
MIN_GUEST_MB = 1024        # below this the VM is not started
OVERHEAD_MB = 256          # QEMU's own memory, inside the ceiling
GB = 1000 ** 3
# The firmware's chassis type (SMBIOS 3.x, 7.4.1): portable, laptop, notebook, hand held, sub notebook, tablet,
# convertible, detachable. A Lenovo V15 reports 10. Unknown or any other type: not a laptop.
LAPTOP_CHASSIS = frozenset({8, 9, 10, 11, 14, 30, 31, 32})
CHASSIS_FILE = os.environ.get('THINCLIENT_CHASSIS', '/sys/class/dmi/id/chassis_type')
MEMORY_FILE = os.path.join(RUN, 'memory.json')   # memory_step's state while the VM runs
GIVE_BACK_SLACK_MB = 64    # the balloon counts as done within this much of its target

OFF, REFUSED, READY = 'off', 'refused', 'ready'
NO_IMAGE = f"the build VM's system is not on {PART} yet (fetched from the update server when every other condition holds)"


# ---------- the settings ----------

def admin_keys(path=None):
    """The admins' SSH public keys in force (admin.ssh_keys, P287: thinclient-settings writes them for the thin client's
    own SSH): each line checked again, at most ten; [] when the file is missing."""
    try:
        with open(path or tcsettings.ADMIN_KEYS_FILE, encoding='utf-8') as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [k for k in (line.strip() for line in lines) if tcsettings.ADMIN_KEY.match(k)][:10]


def settings(path=None, keys_path=None):
    """The build VM's settings in force: thinclient-settings' file, each value checked again (a bad value: its default,
    a number out of range: kept within it); the defaults when the file is missing or unreadable. 'admin_keys': the
    admins' SSH keys (admin_keys)."""
    out = dict(tcsettings.DEFAULTS['builds'], machines=[], skip_machines=[], admin_keys=admin_keys(keys_path))
    try:
        with open(path or tcsettings.BUILDS_FILE, encoding='utf-8') as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return out
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get('enabled'), bool):
        out['enabled'] = raw['enabled']
    for name in ('machines', 'skip_machines'):
        if isinstance(raw.get(name), list):
            out[name] = [m for m in raw[name] if isinstance(m, str) and tcsettings.BUILD_MACHINE.match(m)]
    for key in ('memory_percent', 'cpu_percent', 'disk_gb', 'idle_stop_minutes', 'host_reserve_mb',
                'give_back_minutes'):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            low, high = tcsettings.LIMITS['builds.' + key]
            out[key] = min(max(value, low), high)
    return out


def machine(sys_net=SYS_NET, tailnet_conf=TAILNET_CONF):
    """(this thin client's private-network name, the last six hex digits of its first wired card's address), as
    thinclient-tailnet names the node (without its "-weak" ending); ('', '') when there is no wired card."""
    try:
        with open(tailnet_conf, encoding='utf-8') as handle:
            prefix = json.load(handle).get('hostname_prefix') or 'thinclient'
    except (OSError, ValueError, AttributeError):
        prefix = 'thinclient'
    try:
        names = sorted(os.listdir(sys_net))
    except OSError:
        return '', ''
    for name in names:
        if name == 'lo' or name.startswith(('tailscale', 'wl')):
            continue
        try:
            with open(os.path.join(sys_net, name, 'address'), encoding='utf-8') as handle:
                mac = handle.read().strip().replace(':', '')
        except OSError:
            continue
        if re.fullmatch(r'[0-9a-f]{12}', mac) and mac != '000000000000':
            return f'{prefix}-{mac[-6:]}', mac[-6:]
    return '', ''


def builder_name(short):
    """The VM's own private-network name: builder-1a2b3c (never the thin client's)."""
    return f'builder-{short}' if short else 'builder'


def selected(cfg, name, short):
    """True when the settings are on for this thin client: not in skip_machines, and machines is empty (every thin
    client) or names it (its name or its address end)."""
    def listed(names):
        return bool(name and name in names) or bool(short and short in names)
    if listed(cfg['skip_machines']):
        return False
    return not cfg['machines'] or listed(cfg['machines'])


# ---------- the PC ----------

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


def chassis_type(path=None):
    """The firmware's chassis type (DMI), 0 when it cannot be read."""
    try:
        with open(path or CHASSIS_FILE, encoding='ascii') as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return 0


def is_laptop(chassis):
    return chassis in LAPTOP_CHASSIS


def threads():
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def shares(cfg, mem_mb, cpu_threads):
    """The VM's ceilings: {'memory_max_mb' (the service's MemoryMax while someone is signed in: builds.memory_percent),
    'guest_mb' (the VM's memory then: that ceiling less QEMU's own), 'night_max_mb' and 'night_guest_mb' (the same while
    nobody is signed in: the PC's memory less builds.host_reserve_mb, never below the first), 'cpus' (the VM's
    processors), 'cpu_quota' (the service's CPUQuota, percent of one thread)}. QEMU is given night_guest_mb; the
    balloon takes it down to guest_mb while someone is signed in."""
    ceiling = mem_mb * cfg['memory_percent'] // 100
    night = max(ceiling, mem_mb - cfg['host_reserve_mb'])
    cpu_threads = max(1, cpu_threads)
    return {'memory_max_mb': ceiling, 'guest_mb': max(0, ceiling - OVERHEAD_MB),
            'night_max_mb': night, 'night_guest_mb': max(0, night - OVERHEAD_MB),
            'cpus': max(1, cpu_threads * cfg['cpu_percent'] // 100),
            'cpu_quota': max(1, cpu_threads * cfg['cpu_percent'])}


def disk_internal(disk, sys_block=tcown.SYS_BLOCK):
    """True when the whole disk (/dev/sda) is the PC's own: not removable, not on USB (a stick, a USB disk)."""
    if not disk:
        return False
    entry = os.path.join(sys_block, os.path.basename(disk))
    try:
        with open(os.path.join(entry, 'removable'), encoding='ascii') as handle:
            if handle.read().strip() == '1':
                return False
    except OSError:
        return False
    return '/usb' not in os.path.realpath(entry)


def partition_bytes(device, sys_block=tcown.SYS_BLOCK):
    """A partition's size in bytes (the kernel counts 512-byte sectors), 0 when unknown."""
    name = os.path.basename(os.path.realpath(device)) if device else ''
    try:
        with open(os.path.join(sys_block, name, 'size'), encoding='ascii') as handle:
            return int(handle.read().strip()) * 512
    except (OSError, ValueError):
        return 0


def largest_free(path, sector=512, align=MIB):
    """The largest free space between the partitions of a GPT disk (or image file), in bytes, whole MiB from a MiB
    boundary: read only, nothing is written. None when the disk has no whole GPT (an MBR disk, an unreadable one)."""
    gap = largest_gap(path, sector, align)
    if gap is None:
        return None if not _gpt(path, sector) else 0
    return gap[1] - gap[0]


def _gpt(path, sector=512):
    try:
        with open(path, 'rb') as handle:
            handle.seek(sector)
            return tcown._header(handle.read(sector))
    except OSError:
        return None


def image_info(folder):
    """The VM's system on TC_BUILD: {'dir', 'version', 'kernel', 'initrd', 'system', 'format'} from image.json, or None
    when there is none or it is not complete (its folder must hold all of IMAGE_FILES). Only fetch writes image.json,
    after every file matched the signed list."""
    try:
        with open(os.path.join(folder, IMAGE_INFO), encoding='utf-8') as handle:
            info = json.load(handle)
    except (OSError, ValueError):
        return None
    version = info.get('version') if isinstance(info, dict) else None
    if not isinstance(version, str) or not VERSION.match(version):
        return None
    where = os.path.join(folder, version)
    paths = [os.path.join(where, name) for name in IMAGE_FILES]
    if not all(os.path.isfile(path) for path in paths):
        return None
    return {'dir': where, 'version': version, 'kernel': paths[0], 'initrd': paths[1], 'system': paths[2],
            'format': 'qcow2'}


def builder_list_ok(info):
    """True when the signed list (builder/latest.json, already accepted by gpgv) has the expected shape: a version, and
    exactly IMAGE_FILES, each with a size within MAX_FILE_BYTES and a SHA-256."""
    if not isinstance(info, dict) or not isinstance(info.get('version'), str) or not VERSION.match(info['version']):
        return False
    files = info.get('files')
    if not isinstance(files, dict) or set(files) != set(IMAGE_FILES):
        return False
    for name, entry in files.items():
        if not isinstance(entry, dict):
            return False
        size, digest = entry.get('size'), entry.get('sha256')
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_FILE_BYTES[name]:
            return False
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
            return False
    return True


def file_matches(path, entry):
    """True when a downloaded file has the size and SHA-256 the signed list gives."""
    try:
        if os.path.getsize(path) != entry['size']:
            return False
        digest = hashlib.sha256()
        with open(path, 'rb') as handle:
            for chunk in iter(lambda: handle.read(MIB), b''):
                digest.update(chunk)
    except OSError:
        return False
    return digest.hexdigest() == entry['sha256']


def stale_versions(folder, keep):
    """The version folders on TC_BUILD that are not in keep (the one in use, the one being fetched): to delete."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(n for n in names if VERSION.match(n) and n not in keep and os.path.isdir(os.path.join(folder, n)))


def data_bytes(fs_bytes):
    """The VM's data disk (a sparse file on TC_BUILD): TC_BUILD less SYSTEM_RESERVE_GB for two system versions, at least
    MIN_DATA_GB; whole MiB."""
    size = max(fs_bytes - SYSTEM_RESERVE_GB * GB, MIN_DATA_GB * GB)
    return size // MIB * MIB


def plan_partition(free_start, free_end, disk_gb, sector=512):
    """Where TC_BUILD goes in the disk's largest free space: (first sector, last sector) of exactly disk_gb (whole MiB,
    from a MiB boundary), or None when the space is too small. free_start/free_end: that space's bytes (largest_gap)."""
    begin = -(-free_start // MIB) * MIB
    size = -(-disk_gb * GB // MIB) * MIB
    if begin + size > free_end:
        return None
    return begin // sector, (begin + size) // sector - 1


def largest_gap(path, sector=512, align=MIB):
    """(start byte, end byte) of the largest free space between the partitions of a GPT disk, whole MiB from a MiB
    boundary: read only. None when the disk has no whole GPT or no free space."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(sector)
            blob = handle.read(sector)
            head = tcown._header(blob)
            if not head:
                return None
            first_usable, last_usable = struct.unpack_from('<QQ', blob, 40)
            handle.seek(head['entries'] * sector)
            table = handle.read(head['count'] * head['entry_size'])
    except OSError:
        return None
    used = []
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if len(entry) >= 48 and entry[:16] != b'\0' * 16:
            used.append(struct.unpack_from('<QQ', entry, 32))
    best, at = None, first_usable
    for start, end in sorted(used) + [(last_usable + 1, last_usable + 1)]:
        if start > at:
            begin = -(-(at * sector) // align) * align
            stop = (start * sector) // align * align
            if stop > begin and (best is None or stop - begin > best[1] - best[0]):
                best = (begin, stop)
        at = max(at, end + 1)
    return best


def partition_number(path, name, sector=512):
    """The number (1-based) of the GPT entry with this name (UTF-16 in the table), 0 when there is none."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(sector)
            head = tcown._header(handle.read(sector))
            if not head:
                return 0
            handle.seek(head['entries'] * sector)
            table = handle.read(head['count'] * head['entry_size'])
    except OSError:
        return 0
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if len(entry) >= 128 and entry[:16] != b'\0' * 16:
            if entry[56:128].decode('utf-16-le', 'replace').split('\0', 1)[0] == name:
                return i + 1
    return 0


def partition_device(disk, number):
    """/dev/sda + 3 -> /dev/sda3; /dev/nvme0n1 + 3 -> /dev/nvme0n1p3 (a disk name ending in a digit takes a p)."""
    return f"{disk}{'p' if disk[-1:].isdigit() else ''}{number}"


def partition_commands(disk, first, last, number_hint='0'):
    """The commands that make TC_BUILD: sgdisk adds one entry in the free space (every other entry stays as it is), the
    kernel is told of that one partition (partx --add; the running system's own partitions are never re-read), then
    its filesystem. {part} is filled in once the entry's number is known."""
    return [
        ['sgdisk', f'--new={number_hint}:{first}:{last}', f'--change-name={number_hint}:{PART}',
         f'--typecode={number_hint}:{PART_TYPE}', disk],
        ['partx', '--add', '--nr', '{number}', disk],
        ['mkfs.ext4', '-q', '-F', '-L', PART, '-m', '0', '{part}'],
    ]


# ---------- the decision ----------

def qualifies(cfg, facts):
    """True when every condition but the VM's own system holds: the PC may fetch it (fetch) or have TC_BUILD made
    (wants_partition)."""
    return decide(cfg, dict(facts, image=facts.get('image') or {'version': ''}))[0] == READY


def wants_partition(cfg, facts):
    """True when TC_BUILD is all that is missing besides the VM's system (an admin key and enough memory included: a PC
    nobody could use never gives up disk space) and the disk's free space holds builds.disk_gb."""
    if facts.get('build_part') or facts.get('free_bytes') is None:
        return False
    size = -(-cfg['disk_gb'] * GB // MIB) * MIB
    if facts['free_bytes'] < size:
        return False
    return qualifies(cfg, dict(facts, build_part='(to be made)', build_bytes=size))


def decide(cfg, facts):
    """(state, reason) from the settings and what was found on this PC. state: OFF (switched off, or not for this
    thin client), REFUSED (on, but a condition does not hold: the reason says which) or READY. facts: 'selected',
    'disk' (the whole disk this start came from, '' unknown), 'internal', 'kvm', 'qemu', 'build_part' (TC_BUILD on that
    disk, ''), 'build_bytes', 'free_bytes' (None: not a GPT disk), 'image' (image_info or None), 'mem_mb', 'threads',
    'too_small' (why the PC is under host.min_cpu_cores or host.min_monitors, tchost.minimums_met; '' when it is not:
    owner, 19 December 2026, the build VM stays only on PCs that could run desks), 'chassis' (chassis_type),
    'desktop' (next to Windows: never)."""
    if not cfg['enabled']:
        return OFF, 'builds are switched off (builds.enabled is false)'
    if not facts.get('selected'):
        return OFF, 'builds are on, but not for this thin client (builds.machines or builds.skip_machines)'
    if is_laptop(facts.get('chassis', 0)):
        return OFF, f"a laptop (chassis type {facts['chassis']}): the build VM is never offered on laptops"
    if facts.get('desktop'):
        return OFF, ('next to Windows: the build VM runs only on a PC that runs the thin client alone')
    if not facts.get('disk'):
        return REFUSED, 'the device this thin client started from is not known'
    if not facts.get('internal'):
        return REFUSED, f"started from a stick or USB disk ({facts['disk']}): builds run only on a PC installed on its own disk"
    if not facts.get('kvm'):
        return REFUSED, 'no virtualization on this PC (/dev/kvm is missing: VT-x/AMD-V off in the firmware, or none)'
    if not facts.get('qemu'):
        return REFUSED, 'QEMU is not in this image'
    if facts.get('too_small'):
        return REFUSED, facts['too_small']
    need = cfg['disk_gb'] * GB
    if not facts.get('build_part'):
        free = facts.get('free_bytes')
        if free is None:
            return REFUSED, f"no build VM disk ({PART}) on {facts['disk']}, and the disk has no GPT to make one in"
        enough = 'enough' if free >= need else 'not enough'
        return REFUSED, (f"no build VM disk ({PART}) on {facts['disk']} yet: {free / GB:.0f} GB free, {enough} for "
                         f"the {cfg['disk_gb']} GB it needs")
    if facts.get('build_bytes', 0) < need:
        return REFUSED, (f"the build VM disk ({facts['build_part']}) has {facts.get('build_bytes', 0) / GB:.0f} GB, "
                         f"less than the {cfg['disk_gb']} GB it needs")
    if not cfg['admin_keys']:
        return REFUSED, 'no admin SSH key in the settings (admin.ssh_keys): nobody could reach the VM'
    share = shares(cfg, facts.get('mem_mb', 0), facts.get('threads', 1))
    if share['guest_mb'] < MIN_GUEST_MB:
        return REFUSED, (f"too little memory: {cfg['memory_percent']} % of {facts.get('mem_mb', 0)} MB leaves the VM "
                         f"{share['guest_mb']} MB, under {MIN_GUEST_MB} MB")
    if not facts.get('image'):
        return REFUSED, NO_IMAGE
    return READY, f'all conditions hold: the VM starts when the admin connects (port {PORT}, private network only)'


# ---------- running it ----------

def properties(share, night=False):
    """The service's ceilings, set on its own unit just before QEMU starts (systemctl set-property --runtime): the
    night ceiling while nobody is signed in. Never swap or zram (MemorySwapMax=0; owner, 21 December 2026)."""
    memory = share['night_max_mb'] if night else share['memory_max_mb']
    return [f"CPUQuota={share['cpu_quota']}%", f"MemoryMax={memory}M", 'MemorySwapMax=0']


def memory_properties(memory_max_mb):
    """The memory ceiling alone, changed while the VM runs (memory_step)."""
    return [f'MemoryMax={memory_max_mb}M', 'MemorySwapMax=0']


def qemu_command(share, image, data, qemu=QEMU, qmp=QMP_SOCKET, keys=KEYS_FILE, hostname=HOSTNAME_FILE,
                 join=None, console=CONSOLE_FILE):
    """QEMU for the build VM: KVM, the capped processors and memory (with a balloon that gives free memory back), its
    own kernel and initrd (direct kernel boot), two virtio disks (the system, replaced at each image update; the data
    disk, its home, SSH host keys and node state), QEMU's user network (outbound only; the VM's SSH forwarded to this
    machine's loopback, where the firewall rule lets only the proxy's user in), the admin's keys, its name and a pending
    join through fw_cfg, no screen, no sound, no USB, no shared folders, its console to a root-only file, a control
    socket (root's) for a clean shutdown; QEMU drops to the user tcbuild once started and runs under its seccomp sandbox
    (elevateprivileges=allow: QEMU 10.0 needs set*uid for that drop; the unit's NoNewPrivileges keeps it from ever
    gaining any)."""
    command = [qemu, '-name', 'builder,process=thinclient-buildvm', '-machine', 'q35,accel=kvm', '-cpu', 'host',
               '-smp', str(share['cpus']), '-m', f"{share['night_guest_mb']}M",
               '-nodefaults', '-no-user-config', '-display', 'none', '-vga', 'none', '-serial', f'file:{console}',
               '-monitor', 'none', '-qmp', f'unix:{qmp},server=on,wait=off',
               '-kernel', image['kernel'], '-initrd', image['initrd'], '-append', KERNEL_ARGS,
               '-drive', f"file={image['system']},format={image['format']},if=virtio,cache=none,discard=unmap",
               '-drive', f'file={data},format=raw,if=virtio,cache=none,discard=unmap',
               '-nic', f'user,model=virtio-net-pci,ipv6=off,hostfwd=tcp:127.0.0.1:{SSH_PORT}-:22',
               '-device', 'virtio-balloon-pci,free-page-reporting=on,deflate-on-oom=on',
               '-device', 'virtio-rng-pci',
               '-fw_cfg', f'name={FW_CFG_KEYS},file={keys}',
               '-fw_cfg', f'name={FW_CFG_HOSTNAME},file={hostname}']
    if join:
        command += ['-fw_cfg', f'name={FW_CFG_JOIN},file={join}']
    return command + ['-sandbox', 'on,obsolete=deny,elevateprivileges=allow,spawn=deny,resourcecontrol=deny',
                      '-run-with', f'user={USER}', '-msg', 'timestamp=on']


def join_record(text, login_server, now):
    """The admin's join key (from standard input) as the record kept on TC_BUILD, or None when it is not one key: one
    line, a pre-auth key's characters only. login_server: the thin client's own private-network server (tailnet.json),
    the only server the VM joins."""
    key = text.strip()
    if '\n' in key or not JOIN_KEY.match(key) or not login_server.startswith('https://'):
        return None
    return {'login_server': login_server, 'key': key, 'time': int(now)}


def firewall_rules(uid, proxy_uid):
    """The nftables table while the VM runs (nft -f -). The VM's SSH forward on this machine's loopback: the proxy's
    user only (the kiosk, the Web and personal browsers and every other user are refused). The VM's own traffic (QEMU's
    user network makes its connections as the user tcbuild): name lookups to systemd-resolved's stub, then the outside
    world only: never this machine (QEMU's address for the host is the PC's own loopback), the office networks or the private
    network. Everything else is untouched."""
    uid, proxy_uid = int(uid), int(proxy_uid)
    return '\n'.join([
        f'table inet {TABLE}',
        f'delete table inet {TABLE}',
        f'table inet {TABLE} {{',
        '  set no_v4 { type ipv4_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V4) + ' } }',
        '  set no_v6 { type ipv6_addr; flags interval; elements = { ' + ', '.join(tcweb.NO_V6) + ' } }',
        '  chain out {',
        '    type filter hook output priority 0; policy accept;',
        f'    tcp dport {SSH_PORT} ct state new meta skuid != {proxy_uid} reject with tcp reset',
        f'    meta skuid {uid} jump guard',
        '  }',
        '  chain guard {',
        '    ct state established,related accept',
        f'    ip daddr {tcweb.RESOLVER} udp dport 53 accept',
        f'    ip daddr {tcweb.RESOLVER} tcp dport 53 accept',
        '    ip daddr @no_v4 reject with icmpx admin-prohibited',
        '    ip6 daddr @no_v6 reject with icmpx admin-prohibited',
        f'    oifname "{INTERFACE}" reject with icmpx admin-prohibited',
        '    accept',
        '  }',
        '}',
        '',
    ])


def input_rules():
    """The build port's own table while the socket listens (nft -f -): a packet to PORT from any interface other than
    the private network's is dropped, even one sent to the private-network address over the office network (as for
    VNC). The socket is bound to that interface as well (BindToDevice)."""
    return (f'table inet {TABLE}_in\n'
            f'delete table inet {TABLE}_in\n'
            f'table inet {TABLE}_in {{\n'
            f'  chain input {{ type filter hook input priority -10; policy accept;\n'
            f'    tcp dport {PORT} iifname != "{INTERFACE}" drop\n'
            f'  }}\n'
            f'}}\n')


def keys_text(cfg):
    """The admin's keys as an authorized_keys file (the VM's build user's; written by its image at its start)."""
    return ''.join(key + '\n' for key in cfg['admin_keys'])


# ---------- on demand: idle ----------

def working(state, now, usage_usec):
    """True when the VM used more than BUSY_PERCENT of one thread since the last idle round (state: that round's
    {'usage_usec', 'at'}): a build is running."""
    before, at = state.get('usage_usec'), state.get('at')
    if isinstance(before, int) and isinstance(at, (int, float)) and now > at and usage_usec is not None:
        return (usage_usec - before) / 1e6 / (now - at) * 100 > BUSY_PERCENT
    return False


def idle_step(state, now, active, connections, usage_usec, idle_minutes):
    """One round of the idle check. state: the last round's {'last_active', 'usage_usec', 'at'} ({} after a start).
    Returns (new state, stop: bool). The VM is in use while a connection is open or it used more than BUSY_PERCENT of
    one thread since the last round; after idle_minutes without either it is stopped."""
    if not active:
        return {}, False
    last = state.get('last_active') or now
    busy = connections > 0 or working(state, now, usage_usec)
    if busy or not state:
        last = now
    out = {'last_active': last, 'usage_usec': usage_usec, 'at': now}
    return out, now - last >= idle_minutes * 60


# ---------- memory follows sign-in ----------

def wants_night(signed_in, desks):
    """True when the VM may have the night ceiling: nobody is signed in (thinclient-profile-ctl's presence said so) and
    no desks run (P281: each desk has its own sign-in, and their VMs hold memory themselves). Unknown: the day share."""
    return signed_in is False and not desks


def memory_step(state, now, night, busy, actual_mb, share, give_back_minutes):
    """One round of memory following sign-in, while the VM runs. state: {'want': 'day' or 'night', 'since', 'pending'}
    (the last round's; written at the start). night: wants_night now. busy: the VM is working (working). actual_mb: the
    VM's memory now (QMP query-balloon), None when unknown. Returns (new state, {'max': MemoryMax to set or None,
    'balloon': the VM's memory to ask for or None, 'stop': reason or ''}).

    Nobody signed in: the ceiling goes up first, then the balloon lets the VM have its night memory. Someone signs in:
    a VM that is working is stopped (owner: "stopped if a person signs in mid-build"); otherwise the balloon takes the
    VM down to its day memory, the ceiling follows once it got there, and a VM that has not given the memory back
    within give_back_minutes is stopped (a build holds it; the person comes first)."""
    want = 'night' if night else 'day'
    act = {'max': None, 'balloon': None, 'stop': ''}
    if want == 'night':
        if state.get('want') != 'night':
            act.update(max=share['night_max_mb'], balloon=share['night_guest_mb'])
        return {'want': 'night', 'since': now if state.get('want') != 'night' else state.get('since', now),
                'pending': False}, act
    if state.get('want') != 'day':
        if busy:
            act['stop'] = 'someone signed in while the VM was working: stopped (the person comes first)'
            return dict(state), act
        act['balloon'] = share['guest_mb']
        return {'want': 'day', 'since': now, 'pending': True}, act
    if not state.get('pending'):
        return dict(state), act
    if actual_mb is not None and actual_mb <= share['guest_mb'] + GIVE_BACK_SLACK_MB:
        act['max'] = share['memory_max_mb']
        return dict(state, pending=False), act
    if now - state.get('since', now) >= give_back_minutes * 60:
        act['stop'] = (f'someone signed in and the VM did not give its memory back within {give_back_minutes} min: '
                       'stopped (the person comes first)')
        return dict(state), act
    act['balloon'] = share['guest_mb']          # asked again: the VM may have freed memory since
    return dict(state), act


def cpu_usage(cgroup=CGROUP):
    """The VM service's processor time so far (cgroup v2 cpu.stat usage_usec), None when unknown."""
    try:
        with open(os.path.join(cgroup, 'cpu.stat'), encoding='ascii') as handle:
            for line in handle:
                if line.startswith('usage_usec '):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


# ---------- the support report ----------

def report(cfg, facts, state, reason, listening, active, since=''):
    """The "Build VM (P279)" section of the support report: plain lines, no screen text."""
    share = shares(cfg, facts.get('mem_mb', 0), facts.get('threads', 1))
    if not cfg['enabled']:
        switch = 'no (builds.enabled is false)'
    elif not facts.get('selected'):
        switch = 'on in the settings, but not for this thin client (builds.machines, builds.skip_machines)'
    else:
        switch = 'yes, for this thin client' + (' (every thin client)' if not cfg['machines'] else '')
    disk = facts.get('disk') or '(not known)'
    started = ('this PC\'s own disk' if facts.get('internal') else 'a stick or USB disk') if facts.get('disk') else \
        'not known'
    free = facts.get('free_bytes')
    if facts.get('build_part'):
        space = f"{PART} {facts['build_part']}, {facts.get('build_bytes', 0) / GB:.0f} GB"
    else:
        space = f'no {PART}; ' + ('free space on the disk: not a GPT disk' if free is None else
                                  f'largest free space on the disk: {free / GB:.0f} GB')
    image = facts.get('image')
    chassis = facts.get('chassis', 0)
    lines = [
        f'switched on: {switch}',
        f"chassis type: {chassis or '(not known)'}" + (' (a laptop: never offered)' if is_laptop(chassis) else ''),
        'next to Windows: ' + ('yes (the build VM is never offered there)' if facts.get('desktop') else 'no'),
        f"virtualization (/dev/kvm): {'present' if facts.get('kvm') else 'missing'}",
        f'started from: {started} ({disk})',
        f"disk: {space} ({cfg['disk_gb']} GB needed)",
        f"VM disk image: {('present' + (' ' + image['version'] if image.get('version') else '')) if image else 'none'}",
        f"admin SSH keys (admin.ssh_keys): {len(cfg['admin_keys'])}",
        f"private-network join key waiting for the VM's next start: {'yes' if facts.get('join') else 'no'}",
        f"shares while running: memory {cfg['memory_percent']} % ({share['memory_max_mb']} of {facts.get('mem_mb', 0)} "
        f"MB) while someone is signed in, {share['night_max_mb']} MB while nobody is (the PC's memory less "
        f"{cfg['host_reserve_mb']} MB), no swap; processor {cfg['cpu_percent']} % ({share['cpus']} of "
        f"{facts.get('threads', 1)} threads), lowest priority; stops after {cfg['idle_stop_minutes']} min idle",
        f"waiting for the admin (port {PORT} on the private network only): {'yes' if listening else 'no'}",
        f"VM running: {'yes' + (' since ' + since if since else '') if active else 'no (nothing held)'}",
    ]
    if not listening and not active:
        lines.append(f'why not: {reason}')
    return '\n'.join(lines)
