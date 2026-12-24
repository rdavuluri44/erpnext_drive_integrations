#!/usr/bin/env python3
"""The pure parts of the thin-client test harness (P303): its settings file, the results lines, the resource check
before a case, the two kinds of locks (the build lock and the pool of virtual-PC places), firmware variables and GRUB's
environment block, waiting for a line on a PC's serial console, the screen-reading comparison, and reading texts from
the module's own files. No virtual PC is started here; everything is unit-tested (tests/test_thinclient_testing.py).

Written with AI assistance (Claude Code).
"""
import ast
import contextlib
import difflib
import errno
import fcntl
import json
import os
import re
import shlex
import time

# ---------------------------------------------------------------------------------------------------- settings
# Every machine-specific value comes from the settings file (default /etc/thinclient-testing.env, or --config FILE);
# the example file next to this one holds neutral placeholders only. Values here are the defaults that are not paths.
DEFAULTS = {
    'TC_BUILD_LOCK': '/srv/build.lock',
    'TC_LOCK_DIR': '/run/thinclient-testing',
    'TC_PLACES': '2',
    'TC_PLACE_WAIT': '3600',
    'TC_DISK_LIMIT': '85',
    'TC_PC_MEMORY_MB': '2048',
    'TC_MEM_MARGIN_MB': '512',
    'TC_MEM_WAIT': '180',
    'TC_MEMORY_HOLD': 'auto',
    'TC_BIG_PC_MEMORY_MB': '9728',
    'TC_BIG_PC_WAIT': '3600',
    'TC_QEMU_IMAGE': '',
    'TC_CONTAINER_PREFIX': 'tc-pc',
    'TC_SNAPSHOT': '20261221T000000Z',
    'TC_BUILDER_IMAGE': 'debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0',
    'TC_FRESH_BASE_FLAGS': '--rebuild-base',
    'TC_VERSION_PREFIX': '',
    'TC_KEEP_SHOTS': '1',
    'TC_KEEP_DISKS': '0',
    'TC_DEADLINE_FACTOR': '1.5',
    # P306: a full round runs on TC_RUNNERS runners (each its own work folder, tools container and disks; one virtual
    # PC at a time each), waits up to TC_DISK_WAIT s for the disk to fall under TC_DISK_LIMIT before a case, and
    # says at the end whether it kept its promise of TC_TARGET_MIN minutes. TC_OPT_OUT: the cases or groups the owner
    # agreed are not run on this machine, by name (anything else whose setting is missing is a FAIL).
    'TC_RUNNERS': '2',
    'TC_DISK_WAIT': '1800',
    'TC_TARGET_MIN': '50',
    'TC_OPT_OUT': '',
    'TC_RESOURCE_WAIT': '3600',
    'TC_DESK_MEMORY_MB': '4096',
}
REQUIRED = ('TC_WORK',)
_VAR = re.compile(r'\$(?:\{(\w+)\}|(\w+))')


def parse_env(text, base=None):
    """KEY=VALUE lines (shell quoting, # comments, $KEY and ${KEY} of earlier keys). No commands are run."""
    out = dict(base or {})
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].strip()
        key, sep, value = line.partition('=')
        if not sep or not re.fullmatch(r'[A-Z_][A-Z0-9_]*', key):
            raise ValueError(f'line {n}: not KEY=VALUE')
        words = shlex.split(value, comments=True, posix=True) if value.strip() else ['']
        value = ' '.join(words)
        out[key] = _VAR.sub(lambda m: out.get(m.group(1) or m.group(2), ''), value)
    return out


def load_config(path=None, environ=None):
    """The settings: DEFAULTS, then the file, then TC_* values from the environment (for one run)."""
    environ = os.environ if environ is None else environ
    path = path or environ.get('TC_CONFIG') or '/etc/thinclient-testing.env'
    with open(path, encoding='utf-8') as f:
        cfg = parse_env(f.read(), DEFAULTS)
    for k, v in environ.items():
        if k.startswith('TC_') and k != 'TC_CONFIG':
            cfg[k] = v
    missing = [k for k in REQUIRED if not cfg.get(k)]
    if missing:
        raise ValueError(f'{path}: missing {", ".join(missing)}')
    cfg.setdefault('TC_RESULTS', os.path.join(cfg['TC_WORK'], 'results'))
    cfg['TC_CONFIG'] = path
    return cfg


# ---------------------------------------------------------------------------------------------------- results
PASS, FAIL, LOOK, NOT_RUN = 'PASS', 'FAIL', 'needs a look', 'not run'
STATUSES = (PASS, FAIL, LOOK, NOT_RUN)


class NotRun(Exception):
    """A case that could not start for want of a resource (no /dev/kvm, memory, disk, no free place in time): "not
    run", never a FAIL. A missing setting or file is not this: see Missing."""


class Missing(Exception):
    """A case whose setting or file is missing (P306, owner, 20 December 2026: no silent skips): a FAIL that names
    what is missing, unless the case is opted out by name in TC_OPT_OUT."""


class Look(Exception):
    """The console says the step passed and only the screen reading differs: "needs a look", never a FAIL."""


def one_line(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def results_line(case, status, detail='', when=None):
    """One results line: UTC time, case, status, detail, separated by tabs (as the rounds of December 2026)."""
    if status not in STATUSES:
        raise ValueError(f'unknown status {status!r}')
    when = when or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    return f'{when}\t{one_line(case)}\t{status}\t{one_line(detail)}\n'


def parse_results_line(line):
    parts = line.rstrip('\n').split('\t')
    if len(parts) != 4 or parts[2] not in STATUSES:
        return None
    return {'when': parts[0], 'case': parts[1], 'status': parts[2], 'detail': parts[3]}


def append_result(path, case, status, detail='', when=None):
    """Appended under a lock on the file, so two PCs that finish together do not mix their lines."""
    line = results_line(case, status, detail, when)
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(line)
        f.flush()
    return line


def summarise(lines):
    """Counts per status; "not run" lines are listed, never counted as passed or failed."""
    counts = {s: 0 for s in STATUSES}
    for line in lines:
        r = parse_results_line(line)
        if r:
            counts[r['status']] += 1
    return counts


# ---------------------------------------------------------------------------------------------------- resources
def mem_available_mb(meminfo='/proc/meminfo'):
    with open(meminfo, encoding='ascii') as f:
        for line in f:
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) // 1024
    raise ValueError('no MemAvailable')


QEMU_MEM = re.compile(r'^(?:size=)?(\d+)([MGmg]?)')


def qemu_unused_mb(proc='/proc'):
    """Memory the running virtual PCs on this machine were given but have not touched yet: for every qemu-system
    process, its -m size less its resident memory. A PC just started holds little, then grows to its full size; the
    free memory read at that moment over-counts by the rest (round 20261220-5fa348b: the second place started while
    the first PC was still small, both grew, and the kernel killed a PC for want of memory). Any PC counts, whoever
    started it (another round, another runner)."""
    total = 0
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return 0
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as f:
                argv = f.read().split(b'\0')
            if not os.path.basename(argv[0]).startswith(b'qemu-system') or b'-m' not in argv:
                continue
            m = QEMU_MEM.match(argv[argv.index(b'-m') + 1].decode('ascii', 'replace'))
            if not m:
                continue
            size = int(m.group(1)) * (1024 if m.group(2) in ('G', 'g') else 1)
            rss = 0
            with open(os.path.join(proc, pid, 'status'), encoding='ascii', errors='replace') as f:
                for line in f:
                    if line.startswith('VmRSS:'):
                        rss = int(line.split()[1]) // 1024
            total += max(0, size - rss)
        except (OSError, IndexError, ValueError):
            continue   # the process ended while it was read
    return total


def mem_for_pcs_mb():
    """Free memory for one more virtual PC: the kernel's available memory less what the running PCs will still take."""
    return mem_available_mb() - qemu_unused_mb()


OOM_KILL = re.compile(r'Out of memory: Killed process \d+ \(([^)]*)\)')


def host_oom_kills(since_epoch, run=None):
    """The kernel's "Out of memory: Killed process" lines since since_epoch (journalctl -k), as 'HH:MM:SS name'; empty
    when none or the journal cannot be read. Says why a virtual PC stopped by itself."""
    import subprocess
    run = run or subprocess.run
    try:
        p = run(['journalctl', '-k', '--no-pager', '-o', 'short-iso', '--since', f'@{int(since_epoch)}'],
                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in (p.stdout or '').splitlines():
        m = OOM_KILL.search(line)
        if m:
            t = re.search(r'T(\d\d:\d\d:\d\d)', line)
            found.append(f"{t.group(1) if t else '?'} {m.group(1)}")
    return found


def disk_percent(path):
    """Used space as df shows it (used / (used + available)), rounded up."""
    st = os.statvfs(path)
    used = (st.f_blocks - st.f_bfree) * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    total = used + avail
    return 0 if total == 0 else -(-used * 100 // total)


def resource_problems(need_mb=0, disk_path='/', disk_limit=85, kvm='/dev/kvm', mem=None, disk=None, exists=None):
    """What stops a case from starting; empty when it can start. mem/disk/exists can be given (tests)."""
    exists = exists or os.path.exists
    problems = []
    if kvm and not exists(kvm):
        problems.append(f'{kvm} is missing')
    d = disk_percent(disk_path) if disk is None else disk
    if d >= disk_limit:
        problems.append(f'disk at {d}% (limit {disk_limit}%)')
    if need_mb:
        m = mem_for_pcs_mb() if mem is None else mem
        if m < need_mb:
            problems.append(f'memory: {m} MB available, {need_mb} MB needed')
    return problems


def wait_for(check, deadline_s, every=2.0, clock=time.monotonic, sleep=time.sleep):
    """check() until it returns something true, or the deadline: its last value."""
    end = clock() + deadline_s
    while True:
        value = check()
        if value or clock() >= end:
            return value
        sleep(every)


# ---------------------------------------------------------------------------------------------------- locks
# Two locks (design 4.3): the build lock (builds, and the 8 GB PC) and a pool of virtual-PC places (flock files
# TC_LOCK_DIR/place.N.lock). The build VM grows its memory only while the build lock is held: its host asks every
# ~15 s, through the guest agent, "flock -n -s BUILD_LOCK true"; that fails while someone holds the lock. So a place
# needs no build lock while memory suffices; when it does not, one memory holder (memhold below) takes the build lock
# for as long as any place is busy, and gives it up when none is.
def try_lock(path, shared=False):
    """An open file holding the lock, or None when someone else holds it."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            return None
        raise
    return fd


def is_held(path):
    """True while someone holds an exclusive lock on path (what the build VM's host asks, as a shared try)."""
    if not os.path.exists(path):
        return False
    fd = try_lock(path, shared=True)
    if fd is None:
        return True
    os.close(fd)
    return False


class LockPool:
    """N places, each an flock file. acquire() takes the first free one, waiting up to a deadline."""

    def __init__(self, folder, count, prefix='place'):
        self.paths = [os.path.join(folder, f'{prefix}.{i}.lock') for i in range(1, int(count) + 1)]
        os.makedirs(folder, exist_ok=True)

    def try_acquire(self):
        for i, p in enumerate(self.paths, 1):
            fd = try_lock(p)
            if fd is not None:
                return i, fd
        return None

    def acquire(self, deadline_s, every=2.0, clock=time.monotonic, sleep=time.sleep):
        got = wait_for(self.try_acquire, deadline_s, every, clock, sleep)
        if not got:
            raise NotRun(f'no virtual-PC place free in {deadline_s} s ({len(self.paths)} places)')
        return got

    @staticmethod
    def release(fd):
        with contextlib.suppress(OSError):
            os.close(fd)

    def busy(self):
        return [p for p in self.paths if is_held(p)]


def memhold(build_lock, pool_folder, places, every=2.0, holder_lock=None, sleep=time.sleep, log=print):
    """The memory holder: one at a time (holder_lock). While any place is busy, hold the build lock (taken as soon
    as it is free: a build that holds it has grown the memory already). Returns when no place is busy."""
    pool = LockPool(pool_folder, places)
    holder_lock = holder_lock or os.path.join(pool_folder, 'memhold.lock')
    me = try_lock(holder_lock)
    if me is None:
        return 'another holder runs'
    held = None
    try:
        while pool.busy():
            if held is None:
                held = try_lock(build_lock)
                if held is not None:
                    log('memory holder: build lock taken (the build VM grows its memory)')
            sleep(every)
        return 'no place busy'
    finally:
        if held is not None:
            os.close(held)
            log('memory holder: build lock given back')
        os.close(me)


# ---------------------------------------------------------------------------------------------------- firmware
SDBOOT_GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'   # systemd-boot's loader variables
EFI_NV_BS_RT = 7


def efi_string(text):
    """systemd-boot's string variables: UTF-16LE with a closing NUL."""
    return text.encode('utf-16-le') + b'\0\0'


def efivarfs_bytes(data, attr=EFI_NV_BS_RT):
    """What a write to /sys/firmware/efi/efivars takes: the 4-byte attributes, then the data."""
    return attr.to_bytes(4, 'little') + data


def fw_vars_json(values, guid=SDBOOT_GUID, attr=EFI_NV_BS_RT):
    """virt-fw-vars --set-json input for string variables, e.g. {'LoaderConfigTimeoutOneShot': '5'}."""
    return json.dumps({'version': 2, 'variables': [
        {'name': name, 'guid': guid, 'attr': attr, 'data': efi_string(str(v)).hex()}
        for name, v in sorted(values.items())]}, indent=1)


# How the start-up menu is opened with no key held (design 4.3, fix 1). Written into the PC's firmware file while the
# PC is off. LoaderConfigTimeoutOneShot: systemd-boot shows its screen (the one line) once, for that many seconds,
# then starts the line; LoaderTimeMenuUSec: what systemd-boot itself would note when its screen was shown (it reads no
# clock in a virtual machine), which makes thinclient-menu-generator open our menu in that start. Non-volatile here,
# so it is deleted again (menu_vars_off) before a start that must not open the menu.
def menu_vars(one_line_seconds=3):
    v = {'LoaderTimeMenuUSec': '1000000'}
    if one_line_seconds:
        v['LoaderConfigTimeoutOneShot'] = str(int(one_line_seconds))
    return v


MENU_VARS_OFF = ('LoaderTimeMenuUSec', 'LoaderConfigTimeoutOneShot')

# ---------------------------------------------------------------------------------------------------- GRUB environment
GRUBENV_HEAD = '# GRUB Environment Block\n'
GRUBENV_SIZE = 1024


def grubenv_parse(data):
    text = data.decode('utf-8', 'replace') if isinstance(data, bytes) else data
    if not text.startswith(GRUBENV_HEAD):
        raise ValueError('not a GRUB environment block')
    out = {}
    for line in text[len(GRUBENV_HEAD):].split('\n'):
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            out[k] = v
    return out


def grubenv_block(values):
    body = GRUBENV_HEAD + ''.join(f'{k}={v}\n' for k, v in values.items())
    if len(body.encode()) > GRUBENV_SIZE:
        raise ValueError('GRUB environment block over 1024 bytes')
    return (body + '#' * (GRUBENV_SIZE - len(body.encode()))).encode()


def grubenv_set(data, updates):
    values = grubenv_parse(data)
    for k, v in updates.items():
        if v is None:
            values.pop(k, None)
        else:
            values[k] = v
    return grubenv_block(values)


# ---------------------------------------------------------------------------------------------------- console markers
ANSI = re.compile(rb'\x1b\[[0-9;?=]*[a-zA-Z]')
FIRMWARE_START = re.compile(rb'BdsDxe: starting|Booting from |reboot: Restarting system')


POWERED_OFF = r'reboot: Power down|reboot: System halted'   # the kernel's last line when the PC turns itself off


class Console:
    """A PC's serial log, read as it grows. Every wait has a deadline and counts only lines after a mark (a power-on
    or the step before), so a line of an earlier start never counts (design 4.3, fix 2)."""

    def __init__(self, path, clock=time.monotonic, sleep=time.sleep):
        self.path, self.clock, self.sleep = path, clock, sleep

    def text(self):
        try:
            with open(self.path, 'rb') as f:
                return f.read()
        except FileNotFoundError:
            return b''

    def mark(self):
        return len(self.text())

    def lines(self, since=0):
        return [ANSI.sub(b'', l).decode('utf-8', 'replace').replace('\r', '')
                for l in self.text()[since:].split(b'\n')]

    def find(self, pattern, since=0, count=1):
        rx = re.compile(pattern)
        hits = [l for l in self.lines(since) if rx.search(l)]
        return hits[count - 1] if len(hits) >= count else None

    def wait(self, pattern, deadline_s, since=0, count=1, fail=None, every=0.5, gone=None, gone_every=15.0):
        """The count-th line matching pattern after since, or None at the deadline. A line matching fail (e.g. a
        kernel panic) ends the wait at once: returned as ('fail', line).
        gone: a check, made every gone_every s, that the PC's QEMU process has ended. Ended after the PC powered
        itself off (POWERED_OFF on the console), nothing more can come: None at once. Ended without that (killed, e.g.
        by the kernel for want of memory): ('gone', the last console line), so the case does not wait out its deadline
        on a PC that is not there (round 20261220-5fa348b: "update" waited 15 min on a PC killed at 17:12)."""
        frx = re.compile(fail) if fail else None
        last = [self.clock()]

        def check():
            if frx:
                for l in self.lines(since):
                    if frx.search(l):
                        return ('fail', l)
            hit = self.find(pattern, since, count)
            if hit is not None:
                return ('ok', hit)
            if gone and self.clock() - last[0] >= gone_every:
                last[0] = self.clock()
                if gone():
                    hit = self.find(pattern, since, count)
                    if hit is not None:
                        return ('ok', hit)
                    if self.find(POWERED_OFF, since) is not None:
                        return ('off', None)
                    tail = [l.strip() for l in self.lines(since) if l.strip()]
                    return ('gone', tail[-1] if tail else '')
            return None
        got = wait_for(check, deadline_s, every, self.clock, self.sleep)
        if not got or got[0] == 'off':
            return None
        return got if got[0] in ('fail', 'gone') else got[1]

    def last_firmware_start(self):
        t = self.text()
        return max((m.start() for m in FIRMWARE_START.finditer(t)), default=-1)

    def shell_ready(self, marker=b'Started singletest-shell'):
        """True when the test shell started after the last firmware start (typing into a boot menu picks lines)."""
        t = self.text()
        return t.rfind(marker) > self.last_firmware_start()


# ---------------------------------------------------------------------------------------------------- screen reading
def fold(s):
    s = s.lower().replace('|', 'l').replace('—', '-').replace('…', '...')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9():.,\- ]', ' ', s)).strip()


def best_ratio(text, want):
    if want in text:
        return 1.0
    words, n, top = text.split(' '), len(want.split(' ')), 0.0
    for i in range(len(words)):
        for k in (n - 1, n, n + 1):
            if k > 0:
                top = max(top, difflib.SequenceMatcher(None, ' '.join(words[i:i + k]), want).ratio())
    return top


def ocr_match(text, plus=(), minus=(), plus_min=0.85, minus_max=0.92):
    """Every plus text on the screen, no minus text (case and spacing folded; near matches count). (ok, report)."""
    t, ok, report = fold(text), True, []
    for w in plus:
        r = best_ratio(t, fold(w))
        ok &= r >= plus_min
        report.append(f"{'ok  ' if r >= plus_min else 'MISS'} + {w!r} ({r:.2f})")
    for w in minus:
        r = best_ratio(t, fold(w))
        ok &= r < minus_max
        report.append(f"{'SEEN' if r >= minus_max else 'ok  '} - {w!r} ({r:.2f})")
    return ok, report


def judge(console_ok, screen_ok):
    """Screen reading is a second opinion (design 4.3, fix 3): the console decides; when it says the step passed and
    only the reading differs, a person looks at the screenshot."""
    if not console_ok:
        return FAIL
    return PASS if screen_ok else LOOK


# ---------------------------------------------------------------------------------------------------- texts from code
def py_constants(path):
    """Module-level string constants of a Python file (also files without .py), read without running it."""
    with open(path, encoding='utf-8') as f:
        tree = ast.parse(f.read(), filename=path)
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                continue
            if isinstance(value, str):
                out[node.targets[0].id] = value
    return out


def file_contains(path, text):
    with open(path, encoding='utf-8', errors='replace') as f:
        return text in f.read()


def main(argv):
    """python3 tclib.py memhold BUILD_LOCK POOL_FOLDER PLACES | grubenv FILE [k=v ...] | fwvars k=v ..."""
    if len(argv) == 4 and argv[0] == 'memhold':
        print(memhold(argv[1], argv[2], int(argv[3])), flush=True)
    elif len(argv) >= 2 and argv[0] == 'grubenv':
        with open(argv[1], 'wb') as f:
            f.write(grubenv_block(dict(kv.split('=', 1) for kv in argv[2:])))
    elif argv and argv[0] == 'fwvars':
        print(fw_vars_json(dict(kv.split('=', 1) for kv in argv[1:])))
    else:
        return main.__doc__
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv[1:]))
