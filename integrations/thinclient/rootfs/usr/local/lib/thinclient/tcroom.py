"""The open room and Guest's locked boxes (item 203; the owner's "build" of 29 December 2026 for the plan "a bigger thin
client that remembers"; design: docs/guides/thin-client-personal.md, section 9).

The room: one partition of our own, TC_ROOM, made by the thin client itself in the free space after its own partitions
at a start (a new-layout stick of 16 GB or more, a PC's own disk; never next to Windows, never an old 8 GB-layout
stick). Made again when a start was cut off while making it; never formatted again once finished (its file-system label
is TC_ROOM only after everything in it was written).

A box: one LUKS2 file per person in the room's guest/ folder, of fixed size, taken whole when it is made (first come,
first served; nothing set aside for anybody). Its key comes from the company's server (the box-key contract, version 4:
tcguest.open_box), goes to cryptsetup through a pipe and is never written on the PC.
No box at all on a thin client whose session key lies in the clear (no vault): box_allowed().

The pure parts (which device may have a room, where it goes, how much Guest may use, which boxes may go) are plain
functions; everything that touches a disk goes through a System, so tests run without one.

Written with AI assistance (Claude Code).
"""
import contextlib
import hashlib
import hmac
import json
import os
import re
import subprocess
import time

MIB = 1048576
ROOM_LABEL = 'TC_ROOM'           # the partition's name in the table, and its file system's label once finished
NEW_LABEL = 'TC_ROOM_NEW'        # the file system's label while it is being made
ROOM_TYPE = '8300'
MOUNT = os.environ.get('THINCLIENT_ROOM', '/run/thinclient-room')
RUN = os.environ.get('THINCLIENT_ROOM_RUN', '/run/thinclient-room-state')   # in memory: status, the open box
TC_RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')                # thinclient-tailnet's vault-status
INFO = 'room.json'
GUEST = 'guest'
UNKNOWN = 'unknown.json'
USED = 'used.json'
ANSWER = 'answer.json'
BOX_SUFFIX, NEW_SUFFIX = '.box', '.new'
STATUS = 'status.json'
OPEN = 'open.json'
LOCK = 'lock'

NEW_LAYOUT_DATA_MB = 448        # TC_DATA of a new-layout stick is 512 MB; the 8 GB layout's is 64 MB
ROOM_MIN_MB = 1024              # less free space than this: no room
RESERVE_MB = 1024               # the room keeps this for its later uses; Guest's share is the rest
DESKS_MB = 1024 + 8             # TC_DESKS (tchost.DESKS_PART_MB) and its alignment, kept free when desks may come
BOX_MB = {'stick': 500, 'disk': 5120}   # the plan: up to 500 MB each on a stick, 5 GB on a hard disk
BOX_MIN_MB, BOX_MAX_MB = 64, 16384      # what a server's space_mb may ask for
UNKNOWN_FREEING_DAYS = 30       # an unknown box may give way to a newcomer after this many days unknown
DEFAULT_DAYS = 90
HEX32 = re.compile(r'^[0-9a-f]{32}$')
ORIGIN = re.compile(r'^https://[a-z0-9.-]+(:[0-9]{1,5})?$')
MAPPER = 'tcbox-'
FSCK_OK = (0, 1)                # e2fsck -p: no errors, or errors corrected


def log(text):
    print('thinclient-room: ' + text, flush=True)


# ---------- which device, and where the room goes (pure) ----------

def may_have_room(kind, removable, data_mb, others=0, desk=False, mode=False, gpt=True):
    """(True, '') when this device may get a room, else (False, why). kind: 'stick' (the stick layout, started from
    it: a stick or an erase-installed disk) or 'desktop' (the office desktop, tc_route=desktop); removable: a USB or
    removable disk; data_mb: its TC_DATA's size; others: how many other systems are on the PC."""
    if desk:
        return False, "a desk VM: the room is the PC's"
    if mode:
        return False, "a start of the start menu's tools"
    if kind not in ('stick', 'desktop'):
        return False, 'the device this start came from is not known'
    if not gpt:
        return False, 'the disk has no GPT'
    if others:
        return False, 'next to another system: nothing new beside Windows (owner, 23 December 2026)'
    if kind == 'stick' and removable and data_mb < NEW_LAYOUT_DATA_MB:
        return False, (f'a stick of the 8 GB layout (TC_DATA {data_mb} MB): it gets a room only when written again '
                       'with the new image')
    return True, ''


def disk_reserve_mb(case, gap_mb, builds_on=True, build_gb=60, has_build=False, desks_on=True, has_desks=False,
                    can_build=True, can_host=True):
    """What a PC's own disk keeps free in front of the room for what comes first: the build VM's TC_BUILD
    (build_reserve_mb) and the desks' TC_DESKS, when they are on, could run here and are not made yet. A stick, an
    office desktop: nothing (neither runs there)."""
    if case != 'disk':
        return 0
    out = DESKS_MB if desks_on and can_host and not has_desks else 0
    return out + build_reserve_mb(gap_mb - out, builds_on, build_gb, has_build, can_build)


def last_gap(usable, used, sector=512, align=MIB):
    """(start byte, end byte) of the free space after the last partition, whole MiB, from a table's (first usable,
    last usable) sectors and the entries in use [(first, last), ...]; None when there is none."""
    first_usable, last_usable = usable
    at = max([first_usable] + [end + 1 for _start, end in used])
    begin = -(-(at * sector) // align) * align
    stop = ((last_usable + 1) * sector) // align * align
    return (begin, stop) if stop > begin else None


def read_table(path, sector=512):
    """{'usable': (first, last), 'used': [(first, last)...], 'backup': LBA, 'names': {name: number}} of a GPT disk (or
    image file), read only; None when it has no whole primary GPT."""
    import struct
    import tcown
    try:
        with open(path, 'rb') as handle:
            handle.seek(sector)
            blob = handle.read(sector)
            head = tcown._header(blob)
            if not head:
                return None
            usable = struct.unpack_from('<QQ', blob, 40)
            handle.seek(head['entries'] * sector)
            table = handle.read(head['count'] * head['entry_size'])
    except OSError:
        return None
    used, names = [], {}
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if len(entry) >= 128 and entry[:16] != b'\0' * 16:
            used.append(struct.unpack_from('<QQ', entry, 32))
            names.setdefault(entry[56:128].decode('utf-16-le', 'replace').split('\0', 1)[0], i + 1)
    return {'usable': usable, 'used': used, 'backup': head['backup'], 'names': names}


def build_reserve_mb(gap_mb, builds_on, build_gb, has_build, can_build):
    """The build VM's TC_BUILD comes first ("On a PC that also builds, its 60 GB comes first"): its size is kept free
    when builds are on, this PC could run the build VM (not a laptop, virtualization there) and the free space holds
    it; a PC whose free space could never hold it keeps nothing for it."""
    need = -(-int(build_gb) * 1000 ** 3 // MIB) + 8
    if not builds_on or has_build or not can_build or gap_mb < need:
        return 0
    return need


def plan_room(gap, reserve_mb=0, sector=512):
    """(first sector, last sector) of TC_ROOM in the free space gap = (start byte, end byte), whole MiB, after
    reserve_mb kept free in front of it; None when less than ROOM_MIN_MB is left."""
    if not gap:
        return None
    begin = -(-gap[0] // MIB) * MIB + int(reserve_mb) * MIB
    end = gap[1] // MIB * MIB
    if end - begin < ROOM_MIN_MB * MIB:
        return None
    return begin // sector, end // sector - 1


def guest_share_mb(room_mb):
    """Guest's share of the room: all but RESERVE_MB (the room's later uses)."""
    return max(0, int(room_mb) - RESERVE_MB)


def box_mb(medium, asked=None, share_mb=None):
    """A new box's size: the server's space_mb when it gives one within the limits, else the medium's; never more than
    Guest's share."""
    size = BOX_MB.get(medium, BOX_MB['stick'])
    if isinstance(asked, int) and not isinstance(asked, bool) and BOX_MIN_MB <= asked <= BOX_MAX_MB:
        size = asked
    if share_mb is not None:
        size = min(size, int(share_mb))
    return size


# ---------- no box without a vault (the one place) ----------

def box_allowed(tc_run=None):
    """(True, '') when a box may be opened on this thin client, else (False, why). Only with an open vault
    (thinclient-tailnet's vault-status "open"): the session key that proves this thin client is then sealed in the
    vault or kept in memory with a TPM. A stick from before the vault keeps its key in the clear on TC_DATA ("none"):
    no box there (coordinator, contract review of 28 December 2026); "locked" and "weak" keep no vault either. Guest
    then opens and keeps nothing."""
    try:
        with open(os.path.join(tc_run or TC_RUN, 'vault-status'), encoding='utf-8') as handle:
            got = handle.read().strip() or 'none'
    except OSError:
        got = 'none'
    if got == 'open':
        return True, ''
    return False, f'no box: the vault is "{got}" (the session key is not kept in a vault)'


# ---------- which boxes go (pure; contract version 4, sections 5 and 6) ----------
# Days are counted only in the server's time (`now` in each good `boxes` answer): a box's last use is the server's
# `now` of the first good answer after it was used, and the day a box was first seen as `unknown` is that answer's
# `now` too. A box with no such time yet is never deleted for its days.

def answer_ok(answer):
    """True only for a good answer: ok, both lists of box numbers, and the server's time (never delete otherwise)."""
    if not isinstance(answer, dict) or answer.get('ok') is not True:
        return False
    now = answer.get('now')
    if not isinstance(now, int) or isinstance(now, bool) or now <= 0:
        return False
    for key in ('delete', 'unknown'):
        got = answer.get(key)
        if not isinstance(got, list) or not all(isinstance(b, str) and HEX32.match(b) for b in got):
            return False
    return True


def answer_days(answer):
    days = answer.get('days') if isinstance(answer, dict) else None
    return days if isinstance(days, int) and not isinstance(days, bool) and 1 <= days <= 3650 else DEFAULT_DAYS


def update_unknown(since, answer):
    """{box: the server's time it was first seen as unknown}: boxes still in `unknown` keep their first time; boxes no
    longer in it drop out (30 days "without a break")."""
    now = answer['now']
    out = {}
    for box in answer.get('unknown', []):
        first = since.get(box)
        out[box] = first if isinstance(first, int) and not isinstance(first, bool) and 0 < first <= now else now
    return out


def update_used(uses, boxes, answer):
    """{box: {'used': server time or None, 'pending': bool}}: a box used since the last good answer takes that
    answer's `now` as its last use; boxes no longer in the room drop out."""
    now = answer['now']
    out = {}
    for box in boxes:
        got = uses.get(box) if isinstance(uses.get(box), dict) else {}
        used = got.get('used') if isinstance(got.get('used'), int) and not isinstance(got.get('used'), bool) else None
        out[box] = {'used': now if got.get('pending') else used, 'pending': False}
    return out


def to_delete(boxes, answer, open_box=''):
    """The boxes to delete now, whatever the room's space: those in `delete`, and those in `unknown` unused for the
    answer's `days` in the server's time. Never the open one, never one in neither list, never one with no server
    time. boxes: {box: {'mb', 'used'}} (used: server time or None)."""
    if not answer_ok(answer):
        return []
    days, now = answer_days(answer), answer['now']
    out = {b for b in answer['delete'] if b in boxes and b != open_box}
    for box in answer['unknown']:
        used = boxes.get(box, {}).get('used')
        if box in boxes and box != open_box and isinstance(used, int) and now - used >= days * 86400:
            out.add(box)
    return sorted(out)


def to_free(boxes, answer, since, need_mb, free_mb, open_box=''):
    """When a new box needs need_mb and free_mb is free (section 6): the boxes that may go, in order, only as many as
    needed: every box in `delete`, then boxes `unknown` for at least 30 days without a break, the one unused longest
    first. None when even that is not enough, or there is no good answer (then nothing goes: free = 0)."""
    if free_mb >= need_mb:
        return []
    if not answer_ok(answer):
        return None
    now = answer['now']
    out = [b for b in answer['delete'] if b in boxes and b != open_box]
    room = free_mb + sum(boxes[b]['mb'] for b in out)
    old = [b for b in answer['unknown'] if b in boxes and b != open_box and b not in out
           and isinstance(since.get(b), int) and now - since[b] >= UNKNOWN_FREEING_DAYS * 86400]
    old.sort(key=lambda b: boxes[b]['used'] if isinstance(boxes[b].get('used'), int) else 0)
    for box in old:
        if room >= need_mb:
            break
        out.append(box)
        room += boxes[box]['mb']
    return out if room >= need_mb else None


def report_text(boxes):
    """The `boxes` list of section 5, exactly as sent (and hashed): box, mb, used (the server's time of its last use;
    0 while the server has given none); nothing else."""
    rows = [{'box': b, 'mb': int(boxes[b]['mb']), 'used': int(boxes[b].get('used') or 0)} for b in sorted(boxes)]
    return json.dumps(rows[:200], separators=(',', ':'))


def boxes_signed_text(origin, device, room, at, text):
    """Section 5's signed bytes: six lines, UTF-8, none at the end."""
    return '\n'.join(('tc-guest-boxes-v2', origin, device, room, str(int(at)),
                      hashlib.sha256(text.encode('utf-8')).hexdigest())).encode('utf-8')


# ---------- a test stand-in for the server's key (tests and the virtual PC only) ----------

STAND_IN_SEED = 'test-stand-in-seed'


def stand_in_answer(person, run_dir=None):
    """TEST STAND-IN, NOT FOR USE: an answer shaped like open_box's ({'box', 'key', 'new', 'space_mb'}) made from a
    seed that root put into memory for a test (RUN/test-stand-in-seed: tmpfs, never a disk); None without the seed,
    and then the real server is asked (tcguest.open_box). For trying the room and its boxes in a virtual PC before the
    ERP's side exists."""
    folder = run_dir or RUN
    try:
        with open(os.path.join(folder, STAND_IN_SEED), 'rb') as handle:
            seed = handle.read(256).strip()
    except OSError:
        return None
    if len(seed) < 16 or not isinstance(person, str) or not person:
        return None
    box = hmac.new(seed, b'box\n' + person.encode('utf-8'), hashlib.sha256).hexdigest()[:32]
    key = hmac.new(seed, b'key\n' + person.encode('utf-8'), hashlib.sha256).digest()
    return {'box': box, 'key': key, 'new': False, 'space_mb': None}


# ---------- files ----------

def read_json(path, default):
    try:
        with open(path, encoding='utf-8') as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        return default
    return got if isinstance(got, type(default)) else default


def write_json(path, value, mode=0o600):
    with open(path + '.tmp', 'w', encoding='utf-8') as handle:
        json.dump(value, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path + '.tmp', mode)
    os.replace(path + '.tmp', path)


@contextlib.contextmanager
def locked(run_dir=None):
    """One change to the boxes at a time (the session's opening and closing, the hourly report)."""
    folder = run_dir or RUN
    os.makedirs(folder, mode=0o700, exist_ok=True)
    handle = open(os.path.join(folder, LOCK), 'a+')
    try:
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except ImportError:   # tests on Windows
            pass
        yield
    finally:
        handle.close()


def status(run_dir=None):
    """What the start made of the room ({'room': bool, 'medium', 'why', 'mb'}), for the session and the report."""
    return read_json(os.path.join(run_dir or RUN, STATUS), {})


def write_status(value, run_dir=None):
    folder = run_dir or RUN
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o755)
    write_json(os.path.join(folder, STATUS), value, 0o644)


# ---------- the system (cryptsetup, mount); faked in tests ----------

class System:
    def run(self, command, data=None, timeout=300):
        try:
            done = subprocess.run(command, input=data, capture_output=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as exc:
            return 127, '', str(exc)
        return done.returncode, done.stdout.decode(errors='replace'), done.stderr.decode(errors='replace')

    def ok(self, command, data=None, timeout=300):
        code, _out, err = self.run(command, data, timeout)
        if code:
            log(f'{" ".join(command[:2])}: exit {code}: {err.strip()[-200:]}')
        return code == 0

    def exists(self, path):
        return os.path.exists(path)

    def ismount(self, path):
        return os.path.ismount(path)


class Room:
    """The mounted room: its boxes, Guest's share, and the boxes' life (make, open, close, delete)."""

    def __init__(self, mount=None, run_dir=None, system=None, clock=time.monotonic, medium='stick', room_mb=None):
        self.mount = mount or MOUNT
        self.run_dir = run_dir or RUN
        self.system = system or System()
        self.clock = clock
        self.medium = medium
        self._room_mb = room_mb

    # ----- what is there -----

    @property
    def guest(self):
        return os.path.join(self.mount, GUEST)

    def info(self):
        return read_json(os.path.join(self.mount, INFO), {})

    def ready(self):
        got = self.info().get('room')
        return isinstance(got, str) and bool(HEX32.match(got)) and os.path.isdir(self.guest)

    def number(self):
        return self.info().get('room', '')

    def belongs_to(self, origin):
        """The room belongs to one server (contract section 1): the first address it is used with is kept beside its
        number. True when origin is that server; a room of another address gets no reports, no deletions, no keys."""
        if not ORIGIN.match(origin or ''):
            return False
        info = self.info()
        if not info.get('origin'):
            info['origin'] = origin
            write_json(os.path.join(self.mount, INFO), info)
            return True
        return info['origin'] == origin

    def room_mb(self):
        if self._room_mb is not None:
            return self._room_mb
        try:
            st = os.statvfs(self.mount)
        except (OSError, AttributeError):
            return 0
        return st.f_blocks * st.f_frsize // MIB

    def boxes(self):
        """{box: {'mb', 'used'}}: the finished boxes; their size is the file's, their last use the server's time of
        the first good answer after it was used (None while there was none)."""
        out = {}
        try:
            names = os.listdir(self.guest)
        except OSError:
            return out
        uses = self.uses()
        for name in names:
            box = name[:-len(BOX_SUFFIX)]
            if name.endswith(BOX_SUFFIX) and HEX32.match(box):
                st = os.stat(os.path.join(self.guest, name))
                used = (uses.get(box) or {}).get('used') if isinstance(uses.get(box), dict) else None
                out[box] = {'mb': -(-st.st_size // MIB), 'used': used if isinstance(used, int) else None}
        return out

    def uses(self):
        return read_json(os.path.join(self.guest, USED), {})

    def mark_used(self, box):
        """The box was used: its last use becomes the server's time of the next good answer."""
        uses = self.uses()
        got = uses.get(box) if isinstance(uses.get(box), dict) else {'used': None}
        uses[box] = dict(got, pending=True)
        write_json(os.path.join(self.guest, USED), uses)

    def share_mb(self):
        return guest_share_mb(self.room_mb())

    def free_mb(self):
        """Guest's share less the boxes there (their whole sizes, not their use)."""
        return self.share_mb() - sum(b['mb'] for b in self.boxes().values())

    def path(self, box, suffix=BOX_SUFFIX):
        if not isinstance(box, str) or not HEX32.match(box):
            raise ValueError('not a box number')
        return os.path.join(self.guest, box + suffix)

    def open_box(self):
        got = read_json(os.path.join(self.run_dir, OPEN), {})
        return got.get('box') if isinstance(got.get('box'), str) else ''

    # ----- at the start -----

    def clean_unfinished(self):
        """Boxes being made when a start was cut off (*.new) go; finished ones never. The open-box mark is in memory,
        so a new start has none."""
        gone = []
        with contextlib.suppress(OSError):
            for name in os.listdir(self.guest):
                if name.endswith(NEW_SUFFIX) or name.endswith('.tmp'):
                    with contextlib.suppress(OSError):
                        os.unlink(os.path.join(self.guest, name))
                        gone.append(name)
        return gone

    # ----- the box's life -----

    def make(self, box, key, size_mb):
        """A new box: the file taken whole, LUKS2 with the key through a pipe, ext4 inside, then renamed into place
        (a box is either whole or not there). Never over an existing box."""
        new, final = self.path(box, NEW_SUFFIX), self.path(box)
        if os.path.exists(final):
            return False
        with contextlib.suppress(OSError):
            os.unlink(new)
        name = MAPPER + box
        s = self.system
        ok = s.ok(['fallocate', '-l', f'{int(size_mb)}MiB', new])
        ok = ok and s.ok(['cryptsetup', 'luksFormat', '--batch-mode', '--type', 'luks2', '--pbkdf', 'pbkdf2',
                          '--pbkdf-force-iterations', '1000', '--hash', 'sha256', '--cipher', 'aes-xts-plain64',
                          '--key-size', '512', '--key-file', '-', new], data=key)
        ok = ok and s.ok(['cryptsetup', 'open', '--type', 'luks2', '--key-file', '-', new, name], data=key)
        if ok:
            made = s.ok(['mkfs.ext4', '-q', '-F', '-m', '0', '-L', 'tcbox', '/dev/mapper/' + name])
            s.ok(['cryptsetup', 'close', name])
            ok = made
        if not ok:
            with contextlib.suppress(OSError):
                os.unlink(new)
            return False
        with contextlib.suppress(OSError):
            with open(new, 'rb') as handle:
                os.fsync(handle.fileno())
        os.replace(new, final)
        self._sync_dir()
        log(f'box {box[:6]}... made ({int(size_mb)} MB)')
        return True

    def open(self, box, key, where, uid=0, gid=0):
        """Open and mount the box at where; True when it is mounted. A box that does not open with the key, or whose
        file system cannot be repaired, is left as it is (never deleted for it)."""
        path, name = self.path(box), MAPPER + box
        s = self.system
        if not os.path.exists(path):
            return False
        if s.exists('/dev/mapper/' + name):   # left from a session whose closing did not finish
            s.ok(['cryptsetup', 'close', name])
        if not s.ok(['cryptsetup', 'open', '--type', 'luks2', '--key-file', '-', path, name], data=key):
            log('a box did not open with its key: kept; nothing is kept this time')
            return False
        code, _out, _err = s.run(['e2fsck', '-p', '/dev/mapper/' + name])
        if code not in FSCK_OK:
            log(f"a box's file system could not be repaired (e2fsck {code}): kept; nothing is kept this time")
            s.ok(['cryptsetup', 'close', name])
            return False
        if not s.ok(['mount', '-t', 'ext4', '-o', 'nosuid,nodev,noatime', '/dev/mapper/' + name, where]):
            s.ok(['cryptsetup', 'close', name])
            return False
        with contextlib.suppress(OSError, AttributeError):
            os.chown(where, uid, gid)
        with contextlib.suppress(OSError):
            os.chmod(where, 0o700)
        with contextlib.suppress(OSError):
            os.utime(path)
        write_json(os.path.join(self.run_dir, OPEN), {'box': box, 'where': where})
        return True

    def close(self, where):
        """Sync, unmount and close the open box (its processes were stopped before). A box still busy is detached: it
        goes the moment its last user goes. Returns the box that was open ('' when none)."""
        box = self.open_box()
        s = self.system
        s.run(['sync'])
        if where and s.ismount(where) and not s.ok(['umount', where]):
            s.ok(['umount', '-l', where])
        if box:
            name = MAPPER + box
            if s.exists('/dev/mapper/' + name) and not s.ok(['cryptsetup', 'close', name]):
                s.ok(['cryptsetup', 'close', '--deferred', name])
            with contextlib.suppress(OSError, ValueError):
                os.utime(self.path(box))
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(self.run_dir, OPEN))
        return box

    def delete(self, box):
        """The box goes: its header first (unreadable at once), then the file. Never the open one."""
        if box == self.open_box():
            return False
        path = self.path(box)
        if not os.path.exists(path):
            return False
        self.system.ok(['cryptsetup', 'erase', '--batch-mode', path])
        with contextlib.suppress(OSError):
            os.unlink(path)
        self._sync_dir()
        log(f'box {box[:6]}... deleted')
        return True

    # ----- the server's word (contract section 5) -----

    def unknown_since(self):
        return read_json(os.path.join(self.guest, UNKNOWN), {})

    def take_answer(self, answer):
        """A good `boxes` answer (section 5): the boxes' last uses and their first days as `unknown` in the server's
        time, then what may go now is deleted (an open box when it closes: it is left for the next answer). Returns the
        boxes deleted. Nothing on any other answer."""
        if not answer_ok(answer):
            return []
        write_json(os.path.join(self.guest, USED), update_used(self.uses(), self.boxes(), answer))
        write_json(os.path.join(self.guest, UNKNOWN), update_unknown(self.unknown_since(), answer))
        os.makedirs(self.run_dir, mode=0o700, exist_ok=True)
        # when it came, by this PC's monotonic clock only (never to count days): "an answer at most an hour old"
        write_json(os.path.join(self.run_dir, ANSWER), {'at': self.clock(), 'answer': answer})
        return [box for box in to_delete(self.boxes(), answer, self.open_box()) if self.delete(box)]

    def last_answer(self, max_age=3600):
        got = read_json(os.path.join(self.run_dir, ANSWER), {})
        at = got.get('at')
        if not isinstance(at, (int, float)) or not 0 <= self.clock() - at <= max_age:
            return None
        return got.get('answer')

    def could_have(self, need_mb):
        """`free`: True when a new box of need_mb fits now, or would after section 6's deletions (nothing is deleted
        here)."""
        return to_free(self.boxes(), self.last_answer(), self.unknown_since(), need_mb, self.free_mb(),
                       self.open_box()) is not None

    def room_for(self, need_mb):
        """True when a new box of need_mb fits Guest's share, after giving back what may go (section 6); those boxes
        are deleted only here, after the server said `new: true` (or gave a key for a box whose file is gone)."""
        plan = to_free(self.boxes(), self.last_answer(), self.unknown_since(), need_mb, self.free_mb(),
                       self.open_box())
        if plan is None:
            return False
        for box in plan:
            self.delete(box)
        return self.free_mb() >= need_mb

    def _sync_dir(self):
        with contextlib.suppress(OSError, AttributeError):
            fd = os.open(self.guest, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


def open_for(room, where, uid, gid, ask, tc_run=None, refresh=None):
    """Guest's start (contract section 3): the person's box opened at where. ask(free) asks the server (or the test
    stand-in) and gives {'box', 'key', 'new', 'space_mb'} or {'keep': False, 'reason'}. `new: true` never overwrites a
    file that is there (then nothing is kept); `new: false` without a file makes one with this key; a new file only
    when this request said `free` = 1 and after section 6's deletions left room. A thin client that said it has no
    room keeps nothing, whatever key comes (the key is dropped, nothing written or deleted). refresh(): section 6's `boxes` report, asked first when a new box would not
    fit and there is no answer at most an hour old. Returns {'keep': bool, 'box', 'why'}; never raises: whatever goes
    wrong, Guest opens and keeps nothing."""
    try:
        allowed, why = box_allowed(tc_run)
        if not allowed:
            return {'keep': False, 'why': why}
        if not room.ready():
            return {'keep': False, 'why': 'no room on this PC'}
        if refresh and room.free_mb() < box_mb(room.medium, share_mb=room.share_mb()) and room.last_answer() is None:
            refresh()
        with locked(room.run_dir):
            if room.open_box():
                return {'keep': False, 'why': 'a box is open already'}
            share = room.share_mb()
            free = room.could_have(box_mb(room.medium, share_mb=share))
            got = ask(free) or {}
            box, key = got.get('box'), got.get('key')
            good_key = isinstance(key, (bytes, bytearray)) and len(key) == 32
            if not (isinstance(box, str) and HEX32.match(box) and good_key):
                return {'keep': False, 'why': 'no key: ' + str(got.get('reason') or 'no answer')}
            there = os.path.exists(room.path(box))
            if got.get('new') is True and there:
                return {'keep': False, 'why': 'the server says new, but the file is there: never overwritten'}
            if not there and not free:
                # contract section 3: this request said `free` = 0 (no room). A key may still come, for example with
                # `new: false` after an earlier answer was lost: no file here and no room, so nothing is written,
                # nothing is deleted for it, and the key is dropped.
                got.pop('key', None)
                key = None
                return {'keep': False, 'why': 'said no room; a key came all the same: dropped, nothing written'}
            if not there:
                size = box_mb(room.medium, got.get('space_mb'), share)
                if size < BOX_MIN_MB or not room.room_for(size):
                    return {'keep': False, 'why': 'no room left for a new box'}
                if not room.make(box, bytes(key), size):
                    return {'keep': False, 'why': 'the box could not be made'}
            if not room.open(box, bytes(key), where, uid, gid):
                return {'keep': False, 'why': 'the box did not open'}
            room.mark_used(box)
        return {'keep': True, 'box': box, 'why': ''}
    except Exception as exc:   # noqa: BLE001 - Guest opens whatever happens
        log(f'the box was not opened: {exc.__class__.__name__}: {exc}')
        return {'keep': False, 'why': 'failed'}


def close_for(room, where):
    """Guest's end: the open box synced, unmounted and closed. Never raises."""
    try:
        with locked(room.run_dir):
            box = room.close(where)
            if box:
                room.mark_used(box)
            return box
    except Exception as exc:   # noqa: BLE001
        log(f'the box did not close cleanly: {exc.__class__.__name__}: {exc}')
        return ''
