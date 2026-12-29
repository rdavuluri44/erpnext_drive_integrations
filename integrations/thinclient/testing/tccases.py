#!/usr/bin/env python3
"""The cases of the thin-client test harness (P303) and their runner: the quick check, the full round, single cases.

  tccases.py [--config FILE] quick VERSION_DIR [--base REF --head REF] [--cases a,b]
  tccases.py [--config FILE] full VERSION_DIR [--skip a,b]
  tccases.py [--config FILE] run VERSION_DIR CASE [CASE ...]
  tccases.py list

Every case runs on its own virtual PC in a virtual-PC place (TC_PLACES at a time, shared by every run on the
machine; never the build lock, see tclib.LockPool), after a resource check: a case that cannot start is "not run".
Steps wait for lines on the PC's serial console with deadlines; the screen reading is a second opinion ("needs a
look"). Results: one line per check in TC_RESULTS/VERSION.txt (time, case, PASS / FAIL / needs a look / not run,
detail). Menu texts and console lines are read from the module's own files (TC_SOURCE, default this checkout).

Build once (P303): the version folder is the TEST folder of a production-keyed build (tc-round.sh build): its stick
carries the test add-on, which tcpc lays on again before every power-on. At the end of a run the release folder the
test folder came from is compared with the tested set (release-unchanged): a test never writes the release files.
Written with AI assistance (Claude Code).
"""
import argparse
import concurrent.futures
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402
from tclib import FAIL, LOOK, NOT_RUN, PASS  # noqa: E402
import tcpc  # noqa: E402
import tcbrowser  # noqa: E402  the Browser window's case (owner, 28 December 2026)

MODULE = os.path.dirname(HERE)

# Console lines the harness waits for, with the file of the module that writes them (checked by the unit tests, so a
# changed text in the code fails the pull request instead of a round) (design 4.3, fix 5).
MARKERS = {
    'verified': (r'Image check, slot [AB]: verified ', 'rootfs/usr/lib/live/boot/0031-thinclient-verify',
                 'Image check, slot'),
    'verified_word': (None, 'rootfs/usr/local/lib/thinclient/tc-verify-slot', 'say "verified $want"'),
    'first_start': (r'not enrolled: the first-start page is shown', 'rootfs/usr/local/sbin/thinclient-enrol',
                    'not enrolled: the first-start page is shown'),
    # our menu runs as thinclient-install.service (the generator's own kernel line is below the console's log level)
    'menu_opens': (r'Started thinclient-install\.service', 'rootfs/etc/systemd/system/thinclient-install.service',
                   'Description=Thin client: install on this PC, or remove from it'),
    'disk_menu_written': (r'start menu: written for the PC', 'rootfs/usr/local/sbin/thinclient-stick',
                          "print('start menu: written for ' + (\"the PC's own disk"),
    'slot_good': (r'Finished thinclient-stick-good\.service', 'rootfs/etc/systemd/system/thinclient-stick-good.service',
                  'Description=Mark this stick slot good'),
    'journal_kept': (r'Finished thinclient-journal\.service', 'rootfs/etc/systemd/system/thinclient-journal.service',
                     'Description=Thin client: keep the log across restarts'),
    # P313: a stick's start screen ("Starting the thin client… Press Space for the start menu") is about to show
    # (any of its lines: the console may show only its end)
    'start_key': (r'thinclient-start-key\.service', 'rootfs/etc/systemd/system/thinclient-start-key.service',
                  'Description=Thin client: Press Space for the start menu'),
    'kiosk': (r'Started thinclient-kiosk\.service', 'rootfs/etc/systemd/system/thinclient-kiosk.service',
              'Description=Thin client kiosk'),
    'shell': (re.escape(tcpc.SHELL_MARK), 'test_addon.py', 'Description=Test shell on the second serial port'),
    # the test add-on's own line (a test start, not a release); without it the production-keyed image refuses the
    # test-signed list: the key line, then the stick's stop line
    'addon': (r'TEST start: test add-on loaded', 'test_addon.py', 'TEST start: test add-on loaded'),
    'refused_key': (r"refused the signed list's signature is not one of our keys",
                    'rootfs/usr/local/lib/thinclient/tc-verify-slot',
                    "refused the signed list's signature is not one of our keys"),
    'neither': (r'Neither version on this stick passed its check', 'rootfs/usr/lib/live/boot/0031-thinclient-verify',
                'Neither version on this stick passed its check.'),
}
# Screen texts that are not module constants, with the file that shows them (same unit-test check).
SCREEN = {
    'first_start': ('Set up this Universal Client', 'rootfs/usr/local/sbin/thinclient-enrol'),
    'ms_look': ('look for it', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_found': ('Found', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_done': ('Remove the new stick', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    # make-stick's final screens that rule out the one waited for (P306: the case ends at once, not at its deadline)
    'ms_none': ('No new USB stick found', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_small': ('This stick is too small', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'ms_failed': ('The new stick could not be made', 'rootfs/usr/local/sbin/thinclient-make-stick'),
    'disk_number': ('number of the disk', 'rootfs/usr/local/sbin/thinclient-install'),
    'has_windows': ('has Windows', 'rootfs/usr/local/sbin/thinclient-install'),
    'data_words': ("the thin client's data", 'rootfs/usr/local/sbin/thinclient-install'),
    'take_out': ('Take the stick out', 'rootfs/usr/local/sbin/thinclient-install'),
    'stopped': ('Stopped. Nothing was changed', 'rootfs/usr/local/sbin/thinclient-erase-install'),
    'updating': ('Updating the installed thin client', 'rootfs/usr/local/sbin/thinclient-menu'),
    # both Done texts: "... starts at the next restart" and (an installed version from before the staged update)
    # "... starts after the PC has restarted twice"
    'update_done': ('The new version starts', 'rootfs/usr/local/sbin/thinclient-menu'),
    'reset_word': ('(capital letters) to go ahead', 'rootfs/usr/local/sbin/thinclient-reset'),
    'reset_done': ('Done. The PC restarts now', 'rootfs/usr/local/sbin/thinclient-reset'),
    # a stick's start screen (P313): still on the screen at the deadline of an untouched start = the start hung there
    'start_line': ('Starting the thin client', 'rootfs/usr/local/sbin/thinclient-start-key'),
    # the image check's refusal when neither version passes (Table 5: "as today")
    'refused': ('Neither version on this stick passed its check', 'rootfs/usr/lib/live/boot/0031-thinclient-verify'),
}
# The erase and install prompts (most advanced first): what to type, or a state word.
PROMPTS = [('takeout', r'take the stick out', None), ('notdone', r'not done', None), ('done', r'^done\.', None),
           ('erase', r'type erase', 'ERASE'), ('install', r'type install', 'INSTALL'),
           ('mode', r'type 1 or 2', '1'), ('disk', r'number of the disk', '1')]


def marker(name):
    return MARKERS[name][0]


def menu_texts(source=MODULE):
    """The menu's lines and the loader's one line, read from thinclient-menu and tcsdboot.py (never copied)."""
    m = tclib.py_constants(os.path.join(source, 'rootfs/usr/local/sbin/thinclient-menu'))
    s = tclib.py_constants(os.path.join(source, 'rootfs/usr/local/lib/thinclient/tcsdboot.py'))
    t = {k: m[k] for k in ('THIN', 'THIN_STICK', 'THIN_INSTALLED', 'CHECK', 'INSTALL_LINE', 'ERASE', 'UPDATE',
                           'RESET_HERE', 'RESET_INSTALLED', 'REMOVE_TC', 'MAKESTICK', 'STICK_IN')}
    t['HEAD_STICK'], t['HEAD_DISK'] = s['HEADING_STICK'], s['HEADING_DISK']
    t['PLUGGED'] = t['STICK_IN'].split('.')[0]          # "A thin-client stick is plugged in"
    t['F12'] = 'usually F12' if 'usually F12' in t['STICK_IN'] else t['STICK_IN'].split('(')[-1].rstrip(').')
    t['WINDOWS'] = 'Windows'
    return t


def menu_case(name, t):
    """firmware, start from, PC disk, extra stick, + lines, - lines (the owner's table of 18 December 2026)."""
    H_S, H_D = t['HEAD_STICK'], t['HEAD_DISK']
    W = t['WINDOWS']
    specs = {
        # P313 (owner, 20 December 2026): the PC's own disk shows the loader's whole list at every start, "Thin client
        # (v1.N)", "Reset this thin client", "Make a new stick" (Windows or Linux only when present), whether a stick is
        # in or not; no "Started from" heading and no notice about a plugged-in stick (replaces P296's menu there)
        'disk-nostick': ('uefi', 'disk', 'tc-new', '-', [t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                         [H_D, H_S, W, t['INSTALL_LINE'], t['UPDATE'], t['PLUGGED']]),
        'disk-stickin': ('uefi', 'disk', 'tc-new', 'newstick', [t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                         [H_D, H_S, W, t['UPDATE'], t['PLUGGED']]),
        'stick-blank': ('uefi', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], W, t['UPDATE']]),
        'stick-windows': ('uefi', 'stick', 'win', '-', [H_S, t['THIN_STICK'], W, t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        # an older install that never started with the staged unit: the Update line shows (P296 follow-up, owner,
        # 20 December 2026: such a version gets the stick's version with a one-time start of its own; earlier, from
        # 19 December 2026, the line showed only when the installed thin client noted staged_ok at a good start)
        'stick-tc-newer': ('uefi', 'stick', 'tc-old', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                            t['UPDATE'], t['RESET_INSTALLED'], t['REMOVE_TC'],
                                                            t['MAKESTICK']],
                           [t['INSTALL_LINE']]),
        'stick-tc-same': ('uefi', 'stick', 'tc-new', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                           t['RESET_INSTALLED'], t['REMOVE_TC'], t['MAKESTICK']],
                          [t['UPDATE']]),
        'bios-stick-blank': ('bios', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                             t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        'bios-stick-mbrwin': ('bios', 'stick', 'mbrwin', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['MAKESTICK']],
                              [t['INSTALL_LINE'], t['UPDATE']]),
        'bios-disk': ('bios', 'disk', 'tc-new', '-', [t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                      [H_D, H_S, t['INSTALL_LINE'], t['PLUGGED']]),
    }
    fw, boot, disk, extra, plus, minus = specs[name]
    # "Erase this PC and install the thin client only": on a stick start when the PC's disk has something on it and no
    # thin client is installed there (owner, 20 December 2026: "just remove 2nd lane from bottom")
    if boot == 'stick' and disk != 'blank' and not disk.startswith('tc-'):
        plus = plus + [t['ERASE']]
    else:
        minus = minus + [t['ERASE']]
    return fw, boot, disk, extra, plus, minus


MENU_CASES = ['disk-nostick', 'disk-stickin', 'stick-blank', 'stick-windows', 'stick-tc-newer', 'stick-tc-same',
              'bios-stick-blank', 'bios-stick-mbrwin', 'bios-disk']


# ---------------------------------------------------------------------------------------------------- one run
class Run:
    """One run (quick, full or run). Its cases go to TC_RUNNERS runners (P306): each runner is a Run of its own
    (parent= this one) with its own work folder (WORK/rN), tools container and disks, and runs its cases one after the
    other, each on a virtual-PC place of the machine's pool. The results file, the log and the timings are shared."""

    def __init__(self, cfg, version_dir, parent=None, index=0):
        self.cfg = cfg
        self.parent, self.index = parent, index
        self.prime_lock = threading.Lock()
        if parent is not None:
            for k in ('version_dir', 'version', 'addon', 'results', 'id', 'source', 'texts', 'pool', 'print_lock',
                      'timings', 'statuses', 'log'):
                setattr(self, k, getattr(parent, k))
            self.work = os.path.join(parent.work, f'r{index}')
            os.makedirs(self.work, mode=0o700, exist_ok=True)
            self.box = tcpc.Box(f'{parent.box.name}-r{index}', cfg['TC_QEMU_IMAGE'], self.work, self.version_dir,
                                cfg.get('TC_OLD_VERSION_DIR', ''), cfg.get('TC_OLD_P296_VERSION_DIR', ''))
            return
        self.version_dir = os.path.abspath(version_dir)
        if not os.path.isfile(os.path.join(self.version_dir, 'stick.img')):
            raise SystemExit(f'STOP: no stick.img in {self.version_dir}')
        self.version = os.path.basename(self.version_dir.rstrip('/'))
        # build once: the test add-on in the version folder (tc-round.sh build); without it (a folder built before
        # P303 part B) the stick is used as it is
        self.addon = os.path.isfile(os.path.join(self.version_dir, tcpc.ADDON_FILE))
        self.results = os.path.join(cfg['TC_RESULTS'], f'{self.version}.txt')
        stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
        self.id = f'{self.version}-{stamp}'
        self.work = os.path.join(cfg['TC_WORK'], 'runs', self.id)
        os.makedirs(self.work, mode=0o700, exist_ok=True)
        self.log = os.path.join(self.work, 'run.log')
        self.source = cfg.get('TC_SOURCE') or MODULE
        self.texts = menu_texts(self.source)
        self.pool = tclib.LockPool(cfg['TC_LOCK_DIR'], cfg['TC_PLACES'])
        self.box = tcpc.Box(f"{cfg['TC_CONTAINER_PREFIX']}-{stamp.lower()}-{os.getpid()}", cfg['TC_QEMU_IMAGE'],
                            self.work, self.version_dir, cfg.get('TC_OLD_VERSION_DIR', ''),
                            cfg.get('TC_OLD_P296_VERSION_DIR', ''))
        self.print_lock = threading.Lock()
        self.timings = []
        self.statuses = []   # (case, status) of every result line of THIS run (the file holds earlier runs too)

    def say(self, case, msg):
        with self.print_lock:
            who = f'r{self.index} ' if self.parent is not None else ''
            line = f'[{time.strftime("%H:%M:%S")}] {who}{case}: {msg}'
            print(line, flush=True)
            with open(self.log, 'a') as f:
                f.write(line + '\n')

    def result(self, case, status, detail=''):
        line = tclib.append_result(self.results, case, status, detail)
        with self.print_lock:
            self.statuses.append((case, status))
        self.say(case, line.split('\t', 2)[2].rstrip())

    # ---------------------------------------------------------------- settings a case needs (P306: no silent skips)
    def opted_out(self):
        """The cases the owner agreed are not run here, by name (TC_OPT_OUT: case or group names, comma-separated)."""
        names = [n.strip() for n in re.split(r'[,\s]+', self.cfg.get('TC_OPT_OUT', '')) if n.strip()]
        return set(expand(names)) if names else set()

    def missing(self, case):
        """What the case needs from the settings or the version folder and does not have; None when nothing."""
        need = NEEDS.get(case)
        if need is None:
            return None
        key, kind = need
        if kind == 'addon':
            return None if self.addon else (f'the test add-on ({tcpc.ADDON_FILE}) in the version folder '
                                            '(a folder built before build once)')
        value = self.cfg.get(key, '')
        if not value:
            return f'{key} is not set'
        if kind == 'file' and not os.path.isfile(value):
            return f'{key}: no file {value}'
        if kind == 'stick' and not os.path.isfile(os.path.join(value, 'stick.img')):
            return f'{key}: no stick.img in {value}'
        return None

    def wait_for_disk(self, case):
        """The disk guard: before a case starts, the work folder's disk must be under TC_DISK_LIMIT. With several
        runners another runner's case may be holding gigabytes that go when it ends: wait up to TC_DISK_WAIT s
        (then the resource check says "not run", as before)."""
        limit, wait = int(self.cfg['TC_DISK_LIMIT']), int(self.cfg.get('TC_DISK_WAIT', 1800))
        used = tclib.disk_percent(self.cfg['TC_WORK'])
        if used < limit or wait <= 0:
            return used
        self.say(case, f'disk at {used}% (limit {limit}%): waiting up to {wait} s for space')
        tclib.wait_for(lambda: tclib.disk_percent(self.cfg['TC_WORK']) < limit, wait, 30)
        return tclib.disk_percent(self.cfg['TC_WORK'])

    # ---------------------------------------------------------------- the place, resources, memory
    @contextlib.contextmanager
    def place(self, case, need_mb, mem_wait=None):
        cfg = self.cfg
        self.wait_for_disk(case)
        problems = tclib.resource_problems(0, cfg['TC_WORK'], int(cfg['TC_DISK_LIMIT']))
        if problems:
            raise tclib.NotRun('; '.join(problems))
        idx, fd = self.pool.acquire(int(cfg['TC_PLACE_WAIT']))
        holder = None
        try:
            self.say(case, f'virtual-PC place {idx}')
            if need_mb and tclib.mem_for_pcs_mb() < need_mb and cfg['TC_MEMORY_HOLD'] == 'auto':
                holder = subprocess.Popen(
                    [sys.executable, os.path.join(HERE, 'tclib.py'), 'memhold', cfg['TC_BUILD_LOCK'],
                     cfg['TC_LOCK_DIR'], cfg['TC_PLACES']], start_new_session=True,
                    stdout=open(os.path.join(self.work, 'memhold.log'), 'a'), stderr=subprocess.STDOUT)
            if need_mb:
                mem_wait = int(mem_wait or cfg['TC_MEM_WAIT'])
                got = tclib.wait_for(lambda: tclib.mem_for_pcs_mb() >= need_mb, mem_wait, 3)
                if not got:
                    raise tclib.NotRun(f'memory: {tclib.mem_for_pcs_mb()} MB available, {need_mb} MB needed '
                                       f'after {mem_wait} s')
            problems = tclib.resource_problems(need_mb, cfg['TC_WORK'], int(cfg['TC_DISK_LIMIT']))
            if problems:
                raise tclib.NotRun('; '.join(problems))
            yield idx
        finally:
            self.pool.release(fd)   # the memory holder ends by itself once no place is busy

    def pc(self, case, name, fw, boot, disk, extra='-', memory_mb=None):
        pc = tcpc.PC(self.box, name, fw, boot, disk, extra, memory_mb or int(self.cfg['TC_PC_MEMORY_MB']))
        pc.factor = float(self.cfg['TC_DEADLINE_FACTOR'])
        pc.note = lambda msg: self.say(case, msg)
        if fw == 'bios':   # SeaBIOS reads the kernel and the start-up image through the slow BIOS disk calls
            pc.factor *= 2
        return Pc(self, case, pc)

    def disk(self, name, kind, grubenv=None):
        """A throwaway disk; "tc-new" is the stick layout on the PC's disk after its first start (primed once)."""
        if kind == 'tc-new':
            with self.prime_lock:
                if not os.path.exists(os.path.join(self.work, 'disks', 'base-tc-new.qcow2')):
                    self.box.disk('base-tc-new', 'tcdisk-new')
                    p = tcpc.PC(self.box, 'prime', 'uefi', 'disk', 'base-tc-new', '-',
                                int(self.cfg['TC_PC_MEMORY_MB']))
                    p.note = lambda msg: self.say('prime', msg)
                    p.start()
                    try:
                        if not p.wait(marker('disk_menu_written'), 420):
                            raise RuntimeError("the primed disk did not write its own menu in 420 s")
                        p.wait(marker('shell'), 120)
                        with contextlib.suppress(RuntimeError):
                            p.sh('sync', 30)
                    finally:
                        p.off()
            kind = 'overlay:base-tc-new'
        elif kind == 'tc-staged':
            # an older install that already had a good start with the staged unit (staged_ok=1): only then does a newer
            # stick's menu offer "Update the installed thin client from this stick" (P296, 19 December 2026)
            self.box.disk(name, 'tc-p296')
            p = tcpc.PC(self.box, f'{name}-prime', 'uefi', 'disk', name, '-', int(self.cfg['TC_PC_MEMORY_MB']))
            p.factor = float(self.cfg['TC_DEADLINE_FACTOR'])
            p.note = lambda msg: self.say(f'{name}-prime', msg)
            p.start()
            try:
                if not p.wait(marker('slot_good'), 420):
                    raise RuntimeError('the older install did not mark its slot good in 420 s')
            finally:
                p.off()
            subprocess.run(['rm', '-f', os.path.join(self.work, 'run', f'{name}-prime-vars.fd')])
            return 'primed'
        return self.box.disk(name, kind, grubenv)

    # ---------------------------------------------------------------- running cases
    def run_case(self, name):
        fn, need = CASES[name]
        t0 = time.monotonic()
        status = None
        if name in self.opted_out():   # agreed with the owner, by name: the only "not run" for a missing setting
            self.result(name, NOT_RUN, 'opted out by name in TC_OPT_OUT (agreed with the owner)')
            self.timings.append((name, 0, NOT_RUN))
            return
        try:
            if fn is None:
                raise tclib.NotRun('unknown case')
            gap = self.missing(name)
            if gap:
                raise tclib.Missing(gap)
            if need == 'external':
                fn(self)
            elif need == 'big':   # a PC with 8 GB (the desks PC): its memory plus the margin, the holder grows it
                with self.place(name, int(self.cfg.get('TC_DESKWIN_MEMORY_MB', 8192)) +
                                int(self.cfg['TC_MEM_MARGIN_MB'])):
                    fn(self, name)
            else:
                with self.place(name, need):
                    fn(self, name) if fn.__code__.co_argcount > 1 else fn(self)
            status = 'done'
        except tclib.Missing as exc:   # P306: a setting or file it needs is missing: FAIL, naming it
            self.result(name, FAIL, f'missing: {exc} (or opt it out by name in TC_OPT_OUT, with the owner)')
            status = FAIL
        except tclib.NotRun as exc:
            self.result(name, NOT_RUN, str(exc))
            status = NOT_RUN
        except Exception as exc:   # the harness itself: a person looks, it is not the product failing
            self.result(name, LOOK, f'harness error: {exc}')
            with open(os.path.join(self.work, f'{name}.trace'), 'w') as f:
                f.write(traceback.format_exc())
            status = 'error'
        self.drop_disks(name)
        secs = round(time.monotonic() - t0)
        self.timings.append((name, secs, status))
        self.say(name, f'took {secs} s')

    def drop_disks(self, name):
        """A case's own throwaway disks go as soon as it ends (not at the end of the round): a written stick or an
        install takes gigabytes, and the round must stay under the machine's disk limit. The primed disk the other
        cases are made over (base-tc-new) stays. TC_KEEP_DISKS=1 keeps them all."""
        if self.cfg.get('TC_KEEP_DISKS') == '1':
            return []
        disks = os.path.join(self.work, 'disks')
        gone = []
        for f in sorted(os.listdir(disks)) if os.path.isdir(disks) else []:
            if f.startswith(f'{name}-') or f == f'stick-{name}.qcow2' or f.startswith(f'stick-{name}-'):
                with contextlib.suppress(OSError):
                    os.unlink(os.path.join(disks, f))
                    gone.append(f)
        return gone

    def run_serial(self, names):
        """One runner: its tools container, its cases one after the other (virtual-PC cases first, then the outside
        ones), its disks removed at the end."""
        if not names:
            return
        try:
            self.box.up()
        except Exception as exc:   # the harness itself: every case of this runner is recorded, none is lost
            for n in names:
                self.result(n, LOOK, f'harness error: runner r{self.index} did not start: {exc}')
            return
        try:
            pc_cases = [n for n in names if CASES.get(n, (None, 0))[1] != 'external']
            for n in pc_cases + [n for n in names if n not in pc_cases]:
                self.run_case(n)
        finally:
            self.box.down()
            if self.cfg.get('TC_KEEP_DISKS') != '1':
                subprocess.run(['rm', '-rf', os.path.join(self.work, 'disks')])

    def run_units(self, units, runners=None):
        """units: lists of cases that stay together (a group, or one case). They are split over the runners evenly by
        recorded time (split_units); each runner runs its share one case at a time. Returns the total seconds."""
        n = max(1, min(int(runners or self.cfg.get('TC_RUNNERS') or 1), len(units) or 1))
        secs = recorded_secs(self.cfg)
        plan = split_units(units, n, secs)
        t0 = time.monotonic()
        places = int(self.cfg['TC_PLACES'])
        self.say('run', f'{self.version}: {n} runner(s), {places} virtual-PC place(s) on this machine; work {self.work}'
                 + ('' if places >= n else ' (fewer places than runners: a runner waits for a place)'))
        for i, share in enumerate(plan, 1):
            cases = [c for u in share for c in u]
            est = sum(unit_secs(u, secs) for u in share)
            self.say('run', f'runner r{i} (about {round(est / 60)} min by recorded times): {", ".join(cases)}')
        children = [Run(self.cfg, None, parent=self, index=i) for i in range(1, n + 1)]
        with concurrent.futures.ThreadPoolExecutor(n) as ex:
            list(ex.map(lambda rc: rc[0].run_serial([c for u in rc[1] for c in u]), zip(children, plan)))
        self.release_unchanged()
        total = round(time.monotonic() - t0)
        save_secs(self.cfg, self.timings)
        self.say('run', 'times: ' + ', '.join(f'{n} {s} s' for n, s, _ in self.timings) + f'; total {total} s')
        return total

    def run_cases(self, names, runners=None):
        """Single cases or a list: each case is a unit of its own."""
        return self.run_units([[n] for n in names], runners)


    def release_unchanged(self):
        """Build once: the release folder this test folder was made from still holds exactly the tested set
        (release_scan.py compare). Only for a folder made by tc-round.sh build (release-dir, tested.sha256)."""
        rel = os.path.join(self.version_dir, 'release-dir')
        sums = os.path.join(self.version_dir, 'tested.sha256')
        if not (os.path.isfile(rel) and os.path.isfile(sums)):
            return None
        with open(rel) as fh:
            folder = fh.read().strip()
        p = subprocess.run([sys.executable, '-I', os.path.join(MODULE, 'release_scan.py'), 'compare', folder, sums],
                           capture_output=True, text=True)
        out = tclib.one_line(p.stdout + p.stderr)[:300]
        self.result('release-unchanged', PASS if p.returncode == 0 else FAIL,
                    f'{folder}: ' + (out or f'exit {p.returncode}'))
        return p.returncode == 0


class Pc:
    """A case's virtual PC: tcpc.PC with the case's name on every line, and its disk made through the run."""

    def __init__(self, run, case, pc):
        self.run, self.case, self.pc = run, case, pc

    OWN = ('run', 'case', 'pc', 'kind', 'extra_kind')

    def __getattr__(self, k):
        return getattr(self.pc, k)

    def __setattr__(self, k, v):
        # a setting meant for the PC (addon, heads, cpus, memory_mb, factor) goes to the PC: set on this wrapper it
        # was never seen by start() (addon-off powered on with the add-on on)
        if k in self.OWN:
            object.__setattr__(self, k, v)
        else:
            setattr(self.pc, k, v)

    def say(self, msg):
        self.run.say(self.case, msg)

    def make_disks(self, grubenv=None):
        if self.pc.disk != '-':
            self.run.disk(self.pc.disk, self.kind, grubenv)
        if self.pc.extra != '-':
            self.run.disk(self.pc.extra, self.extra_kind)


def _pc(run, case, fw, boot, disk_kind, extra_kind='-', grubenv=None):
    p = run.pc(case, case, fw, boot, f'{case}-disk' if disk_kind != '-' else '-',
               f'{case}-extra' if extra_kind != '-' else '-')
    p.kind, p.extra_kind = disk_kind, extra_kind
    p.make_disks(grubenv)
    return p


# The firmware found nothing more to start (OVMF): it now waits for a key
FIRMWARE_GAVE_UP = r'No bootable option or device was found'
# A Linux start began: the kernel's first line or our image check (both on the serial console)
START_BEGAN = r'Linux version|Image check, slot'


def started_then(p, pattern, deadline, start_deadline=120):
    """Wait for pattern (e.g. the kiosk), but only while a start is under way (P306): when no Linux start begins
    within start_deadline (no kernel line, no image check), the line cannot come and the wait ends there, not at the
    full deadline (grub-enter waited 450 s on GRUB's own screen on 20 December 2026). The verdict is the same: no
    line. A start that began gets the full deadline, counted from the beginning."""
    t0 = time.monotonic()
    began = p.wait(START_BEGAN + '|' + pattern, start_deadline)
    if not began:
        p.say(f'no start began in {round(time.monotonic() - t0)} s: not waiting the rest of {deadline} s')
        return None
    if re.search(pattern, began):
        return began
    rest = max(1.0, deadline - (time.monotonic() - t0) / max(p.factor, 0.01))
    return p.wait(pattern, rest)


def space_at_start_screen(p, deadline=300, window=240.0):
    """P313 (owner, 20 December 2026): a stick shows no loader screen (systemd-boot: menu-disabled; GRUB: none); the
    thin client's own screen "Starting the thin client… Press Space for the start menu" (thinclient-start-key, for
    boot_menu.stick_seconds, 3 s) opens our menu on Space. Space is pressed every 0.2 s from the image check's line (the
    start-up image, before systemd) until our menu opens, the kiosk starts, or the screen's unit has ended and our menu
    has not followed within 30 s; at most window seconds. Not from the unit's own "Starting" line: the serial console
    shows systemd's lines only from a point of the start that can come after that unit (round of 20 December 2026,
    early-stick-uefi and update-old: only its "Finished" line was there, and no Space was pressed). A Space pressed
    before the screen reads counts too (thinclient-start-key reads the keys already waiting).
    {'screen': the unit's line seen, 'pressed_s', 'opened'}."""
    if not p.wait(marker('verified'), deadline):
        return {'screen': False, 'pressed_s': 0, 'opened': False}
    t0 = time.monotonic()
    ended_at = None
    while time.monotonic() - t0 < window * p.factor:
        p.hmp('sendkey spc')
        time.sleep(0.2)
        if p.console.find(marker('menu_opens') + '|' + marker('kiosk'), p.mark):
            break
        if ended_at is None and p.console.find(START_KEY_ENDED, p.mark):
            ended_at = time.monotonic()
        if ended_at is not None and time.monotonic() - ended_at > 30 * p.factor:
            break
    return {'screen': bool(p.console.find(marker('start_key'), p.mark)),
            'pressed_s': round(time.monotonic() - t0, 1),
            'opened': bool(p.console.find(marker('menu_opens'), p.mark))}


def open_menu(p, one_line=0):
    """A stick (P313): Space at the thin client's start screen ("Press Space for the start menu"), UEFI and BIOS alike;
    the loader shows no screen on a stick any more. The PC's own disk, as before P313: UEFI, the firmware variables
    written before power-on; BIOS, Space from SeaBIOS's start line. Returns the stick's press report (None on a disk)."""
    if p.boot == 'stick':
        p.start()
        got = space_at_start_screen(p)
        p.say(f'Space at the start screen: {got}')
        return got
    if p.fw == 'uefi':
        p.set_fw_vars(tclib.menu_vars(one_line))
    p.start()
    if p.fw == 'bios':
        got = p.press_from_marker('spc', until=r'Image check|' + marker('menu_opens') + '|' + marker('kiosk'))
        p.say(f'Space from the firmware line: {got}')
    return None


# P313: the thin client's line on the PC's own list, with its short number ("Thin client (v1.13)", "v1.13 test")
LIST_THIN = r'Thin client \(v1\.\d+'


def start_list(p, label, deadline=240):
    """P313 (owner, 20 December 2026): the PC's own disk shows the loader's whole list at every start for
    boot_menu.seconds (5 s). The countdown is stopped (any key) and the list read: UEFI, systemd-boot's list is on the
    serial console as well (End, at its last line); BIOS, GRUB's list is on the screen only: Down from SeaBIOS's start
    line. (console line or '', screen reading or '')."""
    if p.fw == 'uefi':
        line = p.wait(re.escape(p.run.texts['MAKESTICK']), deadline) or ''
        if line:
            p.keys('end', gap=0.1)
    else:
        got = p.press_from_marker('down', until=r'Image check|' + marker('menu_opens'), window=15.0)
        p.say(f'Down from the firmware line: {got}')
        line = '' if got['until_seen'] or not got['marker'] else 'GRUB'
    if not line or not p.wait_screen(p.run.texts['MAKESTICK'], 60, label):
        return line, ''
    return line, p.read_screen(label, shoot=False)


def pick_last_of_list(p, label):
    """"Make a new stick", the list's last line (P313), from the stopped list: End, Enter. True when its screen came."""
    p.keys('end', 'ret')
    return p.wait_screen(SCREEN['ms_look'][0], 240, f'{label}-picked')


# thinclient-start-key's unit has ended (its screen is over), or did not run
START_KEY_ENDED = r'Finished thinclient-start-key\.service|thinclient-start-key\.service.* skipped'


MENU_LINE_KEYS = ('THIN', 'THIN_STICK', 'THIN_INSTALLED', 'CHECK', 'INSTALL_LINE', 'ERASE', 'UPDATE', 'RESET_HERE',
                  'RESET_INSTALLED', 'REMOVE_TC', 'MAKESTICK', 'WINDOWS')


def line_number(text, want, known):
    """The line number of want in our menu (a digit picks that line), from a screen reading: each copy of the reading
    (as shown, and two-level) after its "Started from" line; a read line counts only when it is near one of the known
    menu lines (OCR noise such as a stray "Kk)" is dropped)."""
    import difflib
    pieces = re.split(r'(?im)^\s*started from:.*$', text)
    readings = []
    for piece in (pieces[1:] or [text]):
        items = []
        for line in piece.splitlines():
            f = tclib.fold(line)
            if not f:
                continue
            best = max(known, key=lambda k: difflib.SequenceMatcher(None, f, tclib.fold(k)).ratio())
            if difflib.SequenceMatcher(None, f, tclib.fold(best)).ratio() >= 0.75:
                items.append(best)
        if want in items:
            readings.append(items)
    # the fullest reading counts: a copy that dropped a line (a half-read "Thin client (fron this si") would put the
    # wanted line one higher, and the digit would pick its neighbour ("Check this PC" in place of "Update ...")
    return max(readings, key=len).index(want) + 1 if readings else None


def answer_prompts(p, label, deadline, answers=None, every=5.0):
    """Answer the install and erase prompts as they appear (screen reading), until the stick-out, Done or Not done
    screen or the deadline. answers: {prompt: text} overrides (eraseabort). Returns the last state seen."""
    seen, last, end = {}, 'none', time.monotonic() + deadline
    i = 0
    while time.monotonic() < end:
        i += 1
        t = p.read_screen(f'{label}{i}').lower()
        for name, pat, word in PROMPTS:
            n = len(re.findall(pat, t, re.M))
            if n > seen.get(name, 0):
                seen[name] = n
                last = name
                word = (answers or {}).get((name, n), word)
                if word:
                    p.say(f'prompt {name}: typed {word}')
                    p.type(word)
                break
        if last in ('takeout', 'done', 'notdone'):
            # "Take the stick out" follows both "Done." and "Not done (see above).": the same screen says which
            if last == 'takeout':
                last = ('notdone' if re.search(r'not done', t) else
                        'done' if re.search(r'^\W*(\[thin client\]\s*)?done\.', t, re.M) else 'takeout')
            return last
        time.sleep(every)
    return last


# ---------------------------------------------------------------------------------------------------- the cases
def q1_stick_start(run, case='q1-stick-start'):
    """Q1: the stick on a blank UEFI PC: "verified VERSION" on the console, the first-start page on the screen."""
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.start()
    try:
        v = p.wait(marker('verified') + re.escape(run.version), 240)
        fs = v and p.wait(marker('first_start'), 180)
        k = fs and p.wait(marker('kiosk'), 120)
        nomenu = not p.console.find(marker('menu_opens'), p.mark)
        add = p.console.find(marker('addon'), p.mark) if run.addon else True
        screen = bool(k) and p.wait_screen(SCREEN['first_start'][0], 120, 'first-start')
        detail = (f"console: {'verified ' + run.version if v else 'no verified line in 240 s'}; "
                  f"{('test add-on loaded' if add else 'NO test add-on line') if run.addon else 'no add-on in this version'}; "
                  f"{'first-start page started' if fs else 'no first-start line'}; "
                  f"{'kiosk started' if k else 'no kiosk'}; {'no menu' if nomenu else 'menu opened'}; "
                  f"screen: {'first-start page read' if screen else 'first-start page not read'} "
                  f"(shots/{case}-first-start.png)")
        run.result(case, tclib.judge(bool(v and fs and k and nomenu and add), screen), detail)
    finally:
        p.off()


def addon_off(run, case='addon-off'):
    """Build once, the other side: the same test stick with the add-on taken off (the release files and the
    test-signed list only). The production-keyed image must refuse the test key's list and start nothing: the
    refusal on the screen and the PC off by itself. Read from the screen (28 December 2026): without the add-on the
    boot lines are the release's, which has no serial console (serial_log off), so nothing is read from the serial
    port (the test shell's absence there would prove nothing)."""
    if not run.addon:
        raise tclib.NotRun('no test add-on in this version folder (built before build once)')
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.addon = 'off'
    p.start()
    try:
        stop = p.wait_screen_any([SCREEN['refused'][0]], 240, 'refused', every=5.0)
        t1, off = time.monotonic(), None
        while stop and p.alive() and time.monotonic() - t1 < LATER_OFF_DEADLINE:
            time.sleep(5)
        ended = stop and not p.alive()
        if ended and p.switched_off():   # QEMU's own SHUTDOWN event (guest-shutdown), not only a missing process
            off = round(time.monotonic() - t1)
        run.result(case, PASS if stop and off is not None else FAIL,
                   f"add-on {p.addon_report or '?'}; screen: "
                   f"{'the refusal shown' if stop else f'no refusal in 240 s (shots/{case}-refused.png)'}; "
                   + (f'off by itself after {off} s' if off is not None else
                      f'the PC ended without switching off ({p.end_reason() or "no SHUTDOWN event"})' if ended else
                      'not off by itself'))
    finally:
        if p.alive():
            p.off()


def menu(run, case):
    """A start-up menu case. A stick (P313): Space at the thin client's start screen, UEFI and BIOS; its result line
    "<case> start screen" says whether that screen's unit started. The PC's own disk (P313): the loader's whole list,
    read with its countdown stopped (_start_list_case); our menu never opens there. Console decides, the screen is
    checked."""
    name = case[len('menu-'):] if case.startswith('menu-') else case
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk, 'newstick' if extra == 'newstick' else '-')
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    if boot == 'disk':
        _start_list_case(run, case, p, fw, plus, minus)
        return
    pressed = open_menu(p, one_line=3)
    try:
        if boot == 'stick':
            # Space at the start screen opened our menu; the unit's own line is reported, not required (the console
            # may show systemd's lines only from after it)
            run.result(f'{case} start screen', PASS if pressed['opened'] else FAIL,
                       f"Space for {pressed['pressed_s']} s: our menu {'opened' if pressed['opened'] else 'DID NOT OPEN'}; "
                       f"the start screen's unit {'on the console' if pressed['screen'] else 'not on the console'}")
        elif fw == 'uefi':
            one = p.wait(re.escape(head), 120)
            run.result(f'{case} one line', PASS if one else FAIL,
                       head if one else f"console lacks '{head}' in 120 s")
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        how = ('Space at the start screen' if boot == 'stick' else
               'firmware variables (no key)' if fw == 'uefi' else 'Space from the firmware line')
        detail = (f"console: {'our menu opened' if opened else 'our menu did not open in 180 s'} ({how}); "
                  f"screen: {'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'menu not read'} "
                  f"(shots/{case}-menu.png)")
        run.result(case, tclib.judge(bool(opened), screen_ok), detail)
    finally:
        p.off()


def _start_list_case(run, case, p, fw, plus, minus):
    """A menu case on the PC's own disk (P313): the loader's list, its lines as agreed; our menu never opens there."""
    p.start()
    try:
        line, seen = start_list(p, 'list')
        screen_ok, report = tclib.ocr_match(seen, plus, minus) if seen else (False, [])
        version = fw != 'uefi' or bool(re.search(LIST_THIN, line))
        opened = p.console.find(marker('menu_opens'), p.mark)
        where = 'console' if fw == 'uefi' else 'screen'
        detail = (f"{'the start list shown' if line else 'no start list'}"
                  f"{'' if fw != 'uefi' else (' with the short number' if version else ' WITHOUT the short number')}"
                  f" ({where}); screen: "
                  f"{'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'list not read'}"
                  f"{'; OUR MENU OPENED' if opened else ''} (shots/{case}-list.png)")
        run.result(case, tclib.judge(bool(line and version and not opened), screen_ok), detail)
    finally:
        p.off()


def q2_menu_uefi(run, case='q2-menu-uefi'):
    """Q2: the start screen (P313: "Press Space for the start menu"; before, the loader's one line), then our menu,
    UEFI, from the stick on a blank PC."""
    _menu_as(run, case, 'stick-blank')


def _menu_as(run, case, name):
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk)
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    pressed = open_menu(p, one_line=3)
    try:
        one = pressed['opened'] if pressed is not None else p.wait(re.escape(head), 120)
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        first = 'start screen (Space)' if pressed is not None else 'one line'
        how = 'Space at the start screen' if pressed is not None else 'firmware variables, no key'
        detail = (f"console: {first} {'shown' if one else 'not seen'}, our menu {'opened' if opened else 'not opened'}"
                  f" ({how}); screen: "
                  f"{'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'menu not read'}"
                  f" (shots/{case}-menu.png)")
        run.result(case, tclib.judge(bool(one and opened), screen_ok), detail)
    finally:
        p.off()


def nokey(run, case):
    """No key, no variables: what started runs, no menu (stick on a blank PC, or the installed disk)."""
    disk = 'tc-new' if case.endswith('disk') else 'blank'
    p = _pc(run, case, 'uefi', 'disk' if disk == 'tc-new' else 'stick', disk)
    p.start()
    try:
        v = p.wait(marker('verified'), 240)
        k = v and p.wait(marker('kiosk'), 180)
        opened = p.console.find(marker('menu_opens'), p.mark)
        screen = bool(k) and p.wait_screen(SCREEN['first_start'][0], 120, 'started')
        screen_ok = screen and p.screen_check('started', [], [run.texts['HEAD_STICK'], run.texts['MAKESTICK'],
                                                              run.texts['CHECK']], shoot=False)[0]
        run.result(case, tclib.judge(bool(v and k and not opened), screen_ok),
                   f"console: {'verified' if v else 'not verified'}, {'menu opened' if opened else 'no menu'}, "
                   f"{'kiosk started' if k else 'no kiosk'}; screen: "
                   f"{'first-start page, no menu lines' if screen_ok else 'not as expected'} (shots/{case}-started.png)")
    finally:
        p.off()


def q3_nokey_disk(run, case='q3-nokey-disk'):
    nokey(run, case)


# ---------------------------------------------------------------------------------------------------- untouched starts
# 28 December 2026: a stick started with no key at all hung at its start screen on a laptop with Windows beside it,
# while every round passed: the rounds' sticks always started on a PC with a serial port, a UTC clock, a blank disk
# and only once. Here the stick starts untouched on the hp profile (tcpc.PROFILES: no serial port at ttyS0, the clock
# in local time, a disk with Windows' partitions, the panel's size), again and again on the same stick (its vault made
# at the first start, used at the later ones, as at a person's desk), turned off by the power key and once by cutting
# the power. Every result is read from the screen: the page must show within UNTOUCHED_DEADLINE s of each power-on.
UNTOUCHED_DEADLINE = 300   # s from power-on to the page (the laptop took 47 s; a virtual PC on a busy machine is slower)
UNTOUCHED_STARTS = {'untouched': 3, 'untouched-many': 10, 'untouched-release': 2, 'untouched-gpu': 2}
UNTOUCHED_GPU_ADDON = 'tc-test-addon-gpu.img'   # test_addon.py build ... --no-software-render, in the version folder


def _sdboot():
    """The thin client's own tcsdboot (base_cmdline: a line without what a start adds), loaded by its path."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'tcsdboot_harness', os.path.join(MODULE, 'rootfs', 'usr', 'local', 'lib', 'thinclient', 'tcsdboot.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def slot_lines(lines):
    """{entry name: text} of the stick's systemd-boot lines that start a slot (ours, tc_slot=)."""
    return {n: t for n, t in lines.get('entries', {}).items() if t.startswith('# thinclient-sdboot') and 'tc_slot=' in t}


def line_problems(run, lines, addon=None):
    """What is wrong with the stick's boot lines (boot_lines()) for an hp case (28 December 2026). systemd-boot's slot
    lines: their options the release's own (the version folder's stick-cmdline.txt), and with addon True or False the
    add-on's initrd line there or not. GRUB's kernel lines: every word of the release's own options there. Both, and
    stick-cmdline.txt itself: no serial console at all (console=ttyS), so a profile with serial_log on fails here even
    though its stick-cmdline.txt matches. [] when all is right."""
    sd = _sdboot()
    with open(os.path.join(run.version_dir, 'stick-cmdline.txt'), encoding='utf-8') as handle:
        own = sd.base_cmdline(handle.read())
    ours = slot_lines(lines)
    if not ours:
        return ['no slot line on the stick']
    bad = ['stick-cmdline.txt names a serial console (a profile with boot.serial_log on)'] if 'console=ttyS' in own else []
    for path, text in sorted(lines.get('grub', {}).items()):
        for line in text.splitlines():
            if 'linux /' not in line or 'vmlinuz' not in line:
                continue
            if 'console=ttyS' in line:
                bad.append(f'{path}: a kernel line with a serial console')
            missing = sorted(set(own.split()) - set(line.split()))
            if missing:
                bad.append(f'{path}: a kernel line without the release options {" ".join(missing)}')
    for name, text in sorted(ours.items()):
        options = next((line[len('options '):] for line in text.splitlines() if line.startswith('options ')), '')
        got = sd.base_cmdline(options)
        if 'console=ttyS' in got:
            bad.append(f'{name}: a serial console on the line')
        if got != own:
            more, less = sorted(set(got.split()) - set(own.split())), sorted(set(own.split()) - set(got.split()))
            bad.append(f'{name}: not the release options (more: {" ".join(more) or "-"}; less: {" ".join(less) or "-"})')
        has = 'tc-test-addon.img' in text
        if addon is not None and has != addon:
            bad.append(f'{name}: the add-on line {"still there" if has else "missing"}')
    return bad


def untouched_plan(starts):
    """How each start ends: 'key' (the power key, as a person turns the PC off) or 'cut' (the power cut, as a stick
    pulled or a battery run flat); the second start of three or more ends with the cut, so the next start follows a
    start that never shut down."""
    return ['cut' if i == 1 and starts >= 3 else 'key' for i in range(starts)]


def untouched_verdict(results):
    """(status, detail) from [(start number, seconds or None, what the screen showed at the end)]."""
    hung = [r for r in results if r[1] is None]
    parts = [f'start {n}: ' + (f'page in {secs} s' if secs is not None else f'NO PAGE ({seen})') for n, secs, seen in
             results]
    return (FAIL if hung or not results else PASS), '; '.join(parts)


def untouched(run, case):
    """A stick started with no key, UNTOUCHED_STARTS[case] times on the same stick, on the hp profile, read from the
    screen only. untouched-release: the add-on taken off, the release files alone. A stick whose list is signed with
    the production key (a release stick in the version folder) starts; a test stick is refused by design (addon-off
    checks that), read from the screen as "not run: a test stick". untouched-gpu: the add-on built
    --no-software-render (the kiosk's renderer not forced to software)."""
    starts = UNTOUCHED_STARTS[case]
    if case == 'untouched-release' and run.addon:
        # a test build's stick: its list is signed with the test key, which only the add-on brings
        raise tclib.NotRun('a test stick: without its add-on the release image refuses it by design (addon-off); '
                           'this case runs on a version folder whose stick is signed with the production key')
    if case == 'untouched-gpu' and not os.path.isfile(os.path.join(run.version_dir, UNTOUCHED_GPU_ADDON)):
        raise tclib.NotRun(f'no {UNTOUCHED_GPU_ADDON} in the version folder (test_addon.py build '
                           '--no-software-render)')
    p = _pc(run, case, 'uefi', 'stick', 'win')
    p.profile = 'hp'
    if case == 'untouched-release':
        p.addon = 'off'
    if case == 'untouched-gpu':
        p.addon_file = UNTOUCHED_GPU_ADDON
    page, line = SCREEN['first_start'][0], SCREEN['start_line'][0]
    results = []
    try:
        for n, end in enumerate(untouched_plan(starts), 1):
            p.start()
            t0 = time.monotonic()
            got = p.wait_screen_any([page], UNTOUCHED_DEADLINE, f'start{n}', every=5.0)
            secs = round(time.monotonic() - t0) if got else None
            seen = ''
            if not got:
                text = p.last_screen if p.gone else p.read_screen(f'start{n}-end')
                seen = ('the start screen still shown' if tclib.ocr_match(text, [line])[0]
                        else ('last screen read: ' + ' '.join(text.split())[:80]) if text.strip()
                        else 'an empty screen')
                if p.gone:   # it ended during the wait (review, 29 December 2026): how, from QEMU's SHUTDOWN event
                    seen += ('; the PC switched itself off' if p.switched_off()
                             else f'; the PC ended without switching off ({p.end_reason() or "no SHUTDOWN event"})')
            results.append((n, secs, seen))
            p.say(f'start {n}: ' + (f'page in {secs} s' if got else f'no page in {UNTOUCHED_DEADLINE} s ({seen})')
                  + f'; then the {"power key" if end == "key" else "power cut"}')
            if end == 'key':
                if not p.power_key():
                    p.say(f'start {n}: the power key did not turn it off in time; the power was cut')
            else:
                p.off()
    finally:
        if p.alive():
            p.off()
    status, detail = untouched_verdict(results)
    lines = line_problems(run, p.boot_lines())   # the release's own options, never the test's serial console
    if lines:
        status, detail = FAIL, detail + ' | boot lines: ' + '; '.join(lines)
    run.result(case, status, f'hp profile, {starts} start(s): {detail} (shots/{case}-startN.png)')


# ---------------------------------------------------------------------------------------------------- later starts
# 28 December 2026: the stick that hung was a test stick (its list signed with the test key, the add-on on its boot
# line). Its first good start rewrote the boot lines from the release's own (thinclient-stick-boot), which have no
# add-on line, so every later start ran the release image alone, which refused the test-signed list; the refusal went
# to the serial console only and the screen kept the start line until the PC turned off. The rounds never saw it: they
# lay the add-on on again before every power-on (inner_addon). These cases start a stick as a person gets it: the
# add-on laid on once at most, never again; no serial port (the hp profile); read from the screen only.
#   later        the stick with no signed list (tc-round.sh build: NOLIST_STICK; no release mark, no add-on, no test
#                key): the release image starts it "unverified"; every start, the first and LATER_STARTS after it,
#                ended by the power key and by power cuts, must reach the page
#   later-addon  the test stick, the add-on laid on for its first start only: the first start reaches the page, the
#                later ones are refused by design, and the refusal must be READ on the screen (never only the start
#                line), and the PC must then turn itself off
LATER_STARTS = 5            # starts after the first good one (its rewrite of the boot lines comes about 1 min in)
LATER_ADDON_STARTS = 2
LATER_GOOD_WAIT = 150       # s on the page at the first start, so the rewrite (stick-good, then stick-boot) is done
LATER_OFF_DEADLINE = 200    # s from the refusal on the screen to the PC off by itself (0031: 120 s)


def later_plan(later):
    """How each start ends, the first included: the power key, and a power cut at every second later start."""
    return ['key'] + ['cut' if i % 2 else 'key' for i in range(later)]


def later_rewritten(run, p, built):
    """After the first good start (PC off): the stick got its own partition IDs (the first good start's step, P274, after
    which it writes its boot lines again) and its lines hold no add-on and the release's own options. Problems, []
    when right.

    The entries themselves are written again only where their text changes: tcsdboot.plan keeps an entry whose text
    is the same (found in the round of 28 December 2026: on the stick with no signed list, which carries no add-on,
    the first good start leaves its entries as built). So "later" proves the later starts after the first good start's
    changes; that the rewrite drops an add-on line (the owner's stick) is proven by "later-addon", where the text does
    change."""
    now = p.boot_lines()
    bad = [f'after start 1: {b}' for b in line_problems(run, now, addon=False)]
    if built is not None:
        ids = built.get('part_ids') != now.get('part_ids')
        entries = (slot_lines(built), built.get('dates')) != (slot_lines(now), now.get('dates'))
        p.say(f'after start 1: partition IDs {"changed" if ids else "UNCHANGED"}; boot entries '
              f'{"written again" if entries else "as built (the same text: kept, tcsdboot.plan)"}')
        if not ids:
            bad.append('after start 1: the first good start did not give the stick its own partition IDs')
    else:
        p.say(f'after start 1: add-on line {"still there" if any("tc-test-addon.img" in t for t in slot_lines(now).values()) else "gone"}')
    return bad


def later(run, case):
    """The later starts of a stick as a person gets it (see above)."""
    if case == 'later' and not os.path.isfile(os.path.join(run.version_dir, tcpc.NOLIST_STICK)):
        raise tclib.NotRun(f'no {tcpc.NOLIST_STICK} in the version folder (a build from before 28 December 2026)')
    if case == 'later-addon' and not run.addon:
        raise tclib.NotRun('no add-on in the version folder')
    p = _pc(run, case, 'uefi', 'stick', 'win')
    p.profile = 'hp'
    if case == 'later':
        p.stick_file = tcpc.NOLIST_STICK
        p.addon = 'keep'
        plan = later_plan(LATER_STARTS)
    else:
        plan = later_plan(LATER_ADDON_STARTS)
    page, line, refused = SCREEN['first_start'][0], SCREEN['start_line'][0], SCREEN['refused'][0]
    results, bad = [], []
    built = p.boot_lines() if case == 'later' else None   # as written by the build (the add-on not yet laid on)
    if built is not None:
        bad += [f'as built: {b}' for b in line_problems(run, built, addon=False)]
    try:
        for n, end in enumerate(plan, 1):
            if case == 'later-addon':
                p.addon = 'on' if n == 1 else 'keep'
            p.start()
            t0 = time.monotonic()
            want = page if (case == 'later' or n == 1) else refused
            got = p.wait_screen_any([want], UNTOUCHED_DEADLINE, f'start{n}', every=5.0)
            secs = round(time.monotonic() - t0) if got else None
            if not got:
                text = p.last_screen if p.gone else p.read_screen(f'start{n}-end')
                seen = ('only the start screen' if tclib.ocr_match(text, [line])[0]
                        else ('last screen read: ' + ' '.join(text.split())[:80]) if text.strip()
                        else 'an empty screen')
                if p.gone:   # 29 December 2026 (NEG1): it ended; QEMU's SHUTDOWN event says how, its last screen why
                    how = ('the PC switched itself off' if p.switched_off()
                           else f'the PC ended without switching off ({p.end_reason() or "no SHUTDOWN event"})')
                    bad.append(f'start {n}: no "{want}": {how} ({seen})')
                else:
                    bad.append(f'start {n}: no "{want}" in {UNTOUCHED_DEADLINE} s ({seen})')
            results.append(f'start {n}: ' + (f'"{want[:30]}" in {secs} s' if got else 'NOT SHOWN'))
            if n == 1 and got:
                time.sleep(LATER_GOOD_WAIT)   # the first good start's rewrite of the boot lines
            if case == 'later-addon' and n > 1 and got:
                t1 = time.monotonic()
                while p.alive() and time.monotonic() - t1 < LATER_OFF_DEADLINE:
                    time.sleep(5)
                if p.alive():
                    bad.append(f'start {n}: still on {LATER_OFF_DEADLINE} s after the refusal')
                    p.off()
                elif not p.switched_off():   # gone, but not by its own power-off (a crash, a dead container)
                    bad.append(f'start {n}: the PC ended without switching off '
                               f'({p.end_reason() or "no SHUTDOWN event"})')
                else:
                    results[-1] += f', off by itself after {round(time.monotonic() - t1)} s'
                continue
            p.say(results[-1] + f'; then the {"power key" if end == "key" else "power cut"}')
            if end == 'key':
                if not p.power_key():
                    p.say(f'start {n}: the power key did not turn it off in time; the power was cut')
            else:
                p.off()
            if n == 1:
                bad += later_rewritten(run, p, built)
    finally:
        if p.alive():
            p.off()
    end = line_problems(run, p.boot_lines(), addon=False)
    bad += [f'at the end: {b}' for b in end]
    results.append('boot lines at the end: ' + ('the release options, no add-on' if not end else 'WRONG'))
    run.result(case, FAIL if bad else PASS, 'hp profile, ' + '; '.join(results)
               + (' | ' + '; '.join(bad) if bad else '') + f' (shots/{case}-startN.png)')


def early(run, case):
    """"Make a new stick" with a second (old) stick plugged in at power-on: offered and written."""
    fw = case.rsplit('-', 1)[1]
    boot = case.split('-')[1]
    p = _pc(run, case, fw, boot, 'blank' if boot == 'stick' else 'tc-new', 'oldstick')
    if boot == 'disk':   # P313: the PC's own disk: "Make a new stick" is a line of the loader's list
        p.start()
    else:
        open_menu(p)
    try:
        if boot == 'disk':
            line, seen = start_list(p, 'list')
            if not seen:
                run.result(case, FAIL, f"no start list with \"{run.texts['MAKESTICK']}\" (shots/{case}-list.png)")
                return
            if not pick_last_of_list(p, 'list'):
                run.result(case, FAIL, f'"Make a new stick" did not open from the list (shots/{case}-list-picked.png)')
                return
        else:
            if not p.wait(marker('menu_opens'), 180) or not p.wait_screen(run.texts['MAKESTICK'], 120, 'menu'):
                run.result(case, FAIL, f'our menu did not open (shots/{case}-menu.png)')
                return
            # P306: the line picked by its number and its screen checked (3 tries), as the other menu cases do; the
            # keys "End, Enter" pressed blind left the menu open on 20 December 2026 and the case waited 15 min
            if not _pick(p, run.texts['MAKESTICK'], SCREEN['ms_look'][0], 'menu', fallback=('end', 'ret')):
                run.result(case, FAIL, f'"Make a new stick" did not open (shots/{case}-menu-picked3.png)')
                return
        p.keys('ret')
        # "No new USB stick found" and "too small" are final screens (make-stick looks again only on Enter): the case
        # ends there with what was shown; they come first, as "Found" is inside "... found"
        seen = p.wait_screen_any([SCREEN['ms_none'][0], SCREEN['ms_small'][0], SCREEN['ms_found'][0]], 180, 'found')
        if seen != SCREEN['ms_found'][0]:
            run.result(case, FAIL, f"stick not offered: {repr(seen) + ' shown' if seen else 'no answer'} "
                                   f"(shots/{case}-found.png)")
            return
        p.type(os.environ.get('MAKE_WORD', 'YES'))
        done = p.wait_screen_any([SCREEN['ms_failed'][0], SCREEN['ms_done'][0]], 1200, 'written') == \
            SCREEN['ms_done'][0]
    finally:
        p.off()
    labels = p.labels(p.extra)
    ok = 'TC_INSTALL' in labels
    run.result(case, tclib.judge(ok, done), f"stick now: {' '.join(labels)}; screen: "
               f"{'done screen read' if done else 'done screen not read'}")


def journal(run, case):
    """The kept journal: two starts, the earlier one readable from TC_DATA."""
    disk = 'tc-new' if case == 'journal-disk' else 'blank'
    p = _pc(run, case, 'uefi', 'disk' if disk == 'tc-new' else 'stick', disk)
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        if not p.wait(marker('journal_kept'), 180):
            run.result(case, FAIL, 'the kept journal was not set up in 180 s')
            return
        first = p.sh('findmnt -no SOURCE,SIZE /var/log/journal; journalctl -D /var/log/journal --list-boots '
                     '--no-pager | tail -3', 60)
        p.say('1st: ' + tclib.one_line(first))
        with contextlib.suppress(Exception):
            p.sh('logger -t tcharness "marker before restart"; journalctl --sync; systemctl reboot', 20)
        p.remark()
        if not (p.wait(marker('shell'), 420) and p.wait(marker('journal_kept'), 180)):
            run.result(case, FAIL, 'no second start with the kept journal in 600 s')
            return
        out = p.sh('journalctl -D /var/log/journal --list-boots --no-pager | wc -l; journalctl -D /var/log/journal '
                   '-b -1 -t tcharness --no-pager | tail -1', 60)
        lines = out.splitlines()
        boots = int(re.sub(r'\D', '', lines[0]) or 0) if lines else 0
        ok = boots >= 2 and 'marker before restart' in out
        run.result(case, PASS if ok else FAIL, f'starts kept: {boots}; earlier start '
                   f"{'readable' if ok else 'not readable'}")
    finally:
        p.off()


def _pick(p, want, expect, label, fallback=('end', 'up', 'ret')):
    """Pick a menu line by its number (read from the screen); check its screen came up, else again (3 times).
    fallback: the keys when the number is not read (the last line: End, Enter)."""
    for attempt in (1, 2, 3):
        n = line_number(p.read_screen(f'{label}-pick{attempt}'), want,
                        [p.run.texts[k] for k in MENU_LINE_KEYS] + ['Linux'])
        keys = [str(n), 'ret'] if n and n < 10 else list(fallback)
        p.keys(*keys)
        if p.wait_screen(expect, 30, f'{label}-picked{attempt}'):
            return True
    return False


def update(run, case='update', disk_kind='tc-staged'):
    """Update the installed thin client from the stick (an older install primed with a good start, so the line is
    offered), then the same PC from its own disk runs the new version."""
    p = _pc(run, case, 'uefi', 'stick', disk_kind)
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['UPDATE'], 120, 'menu')):
            run.result(case, FAIL, f'no Update line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['UPDATE'], SCREEN['updating'][0], 'menu')
        if not p.wait_screen(SCREEN['update_done'][0], 1800, 'done'):
            run.result(case, FAIL, f'no Done screen in 30 min (shots/{case}-done.png)')
            return
        p.remark()
        p.keys('ret')
        p.wait(r'BdsDxe: loading', 120)
    finally:
        p.off()
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, 'the installed thin client did not start in 15 min')
            return
        def version():
            v = p.sh('cat /run/live/medium/version 2>/dev/null || cat /usr/lib/thinclient/version', 30).splitlines()
            return v[-1].strip() if v else ''
        got, first = version(), ''
        if got != run.version:
            # by design the installed (older) version starts first, seals its vault for the staged update and
            # restarts into it: the PC restarts twice (thinclient-menu, update_installed)
            # The boot line for the new slot is written during that first start, after the add-on was laid on: caught
            # at its restart, the PC is powered off and on, so the add-on is laid on that line too (the test-signed
            # list is refused by the production key without it, as a release must)
            first = f'first start {got}, then '
            if p.wait(r'reboot: Restarting system', 900):
                p.off()
                p.start()
                if p.wait(r'Image check, slot \w: verified ' + re.escape(run.version), 600) and \
                        p.wait(marker('shell'), 300):
                    got = version()
                else:
                    got = f'no start into the new version in 10 min ({p.addon_report})'
            else:
                got = 'no restart into the new version in 15 min'
        run.result(case, PASS if got == run.version else FAIL, f"installed version now: {first}'{got}'")
    finally:
        p.off()


def installfull(run, case='install-full'):
    """Install the thin client next to (stand-in) Windows on a UEFI PC, to the end."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    run.result(case, PASS if last == 'done' and 'TC_DATA' in labels else FAIL,
               f"last screen: {last}; disk now: {' '.join(labels)}")


DESKWIN_SHELL = (# the test shell can be up before thinclient-host-mode.service has decided (seen 20 December 2026: the
                 # mode read as "not decided" at 59 s, decided "host" at 65 s): wait for it, at most 180 s
                 'for i in $(seq 90); do [ -s /run/thinclient/host/mode.json ] && break; '
                 'systemctl -q is-failed thinclient-host-mode.service && break; sleep 2; done; '
                 'echo "host-mode unit: $(systemctl show -p ActiveState --value thinclient-host-mode.service)"; '
                 'cat /proc/cmdline; echo "addon=$(cat /run/thinclient-test-addon 2>/dev/null)"; '
                 'echo "kvm=$([ -e /dev/kvm ] && echo yes || echo no)"; echo "mem_mb=$(free -m | awk \'/^Mem:/{print $2}\')"; '
                 'echo "cpus=$(nproc)"; '   # the mode as thinclient-host-mode.service decided it at this start
                 'echo "mode=$(cat /run/thinclient/host/mode.json 2>/dev/null | tr -d \'\\n\')"; '
                 'thinclient-host is-host && echo host=yes || echo host=no; thinclient-host report 2>&1 | head -30')
# What the PC sees now, after the start settled, against what thinclient-host-mode.service saw early in the start: the
# cores and the connected monitors (a "native" mode is explained by which of them differs)
DESKWIN_DIAG = ('echo "--- now"; ls -l /dev/disk/by-uuid/ 2>&1 | tail -n +2; '
                'python3 -c "import sys; sys.path.insert(0, \'/usr/local/lib/thinclient\'); import tchost; '
                'line = tchost.cmdline(); found = tchost.outputs(); '
                'print(\'cores_now=%d threads_now=%d\' % (tchost.cpu_cores(), tchost.threads())); '
                'print(\'outputs_now=\' + repr([(o.get(\'name\'), o.get(\'connected\')) for o in found]))" 2>&1; '
                'journalctl -b --no-pager -o short-monotonic -u thinclient-host-mode.service 2>&1 | tail -8; '
                'journalctl -b --no-pager -o short-monotonic -u systemd-udev-settle.service -u systemd-udev-trigger.service '
                '2>&1 | tail -4')

# The desks start only once the PC itself is set up (its own enrolment and approval; tchost.host_ready). A virtual PC
# has no company server, so the case stands in for that, in memory only: the enrolment and approval flags go and the
# "joined at this start" file is written. Then the host screen takes monitor 1 and the desks start.
DESKWIN_SETUP = ('rm -f /run/thinclient/enrol-needed /run/thinclient/approval-needed; '
                 'echo stand-in > /run/thinclient/tailnet-ip; echo stand-in done')
# Each unit's state with its name (desk2=inactive: desk 2 held back by memory, owner 21 December 2026)
DESKWIN_STATE = ('thinclient-host report 2>&1 | grep -E "^(desk [0-9]|this PC set up)"; '
                 'echo "units: desk1=$(systemctl is-active thinclient-desk@1.service) '
                 'desk2=$(systemctl is-active thinclient-desk@2.service) '
                 'screen=$(systemctl is-active thinclient-host-screen.service)"; '
                 'echo "qemu=$(pgrep -c -f qemu-system || true)"')
DESKWIN_UP_S = 480
# When the desks do not come up: can this virtual PC run a VM of its own at all (a third level of virtualisation)? The
# desks' own kernel, started for 45 s with KVM and then without it (software only), prints its first lines on a serial
# file: lines with KVM show the desks could start here; none with KVM and some without show the third level is the
# limit, not the thin client.
# When the desks do not come up: can this virtual PC run a VM of its own at all (a third level of virtualisation)? The
# desks' own kernel, started with KVM (and, when that prints nothing, without it: software only) for at most 45 s,
# prints its first lines on a serial file: lines with KVM show the desks could start here; none with KVM and some
# without show the third level is the limit, not the thin client. P306: each try ends as soon as its first bytes are
# there (it only has to show that the kernel prints), and the try runs before the long wait for the desks, not after it.
# The desks' kernel (thinclient-host): next to Windows the host's copy in memory, else the running slot's own
# (/run/live/medium; round 20261221-1354dea: on hpc only the first was looked for, so the try never ran there and its
# desks' result was FAIL instead of "not run" for the third level)
DESK_KERNEL = 'k=/run/thinclient/host/system/vmlinuz; [ -e $k ] || k=/run/live/medium/vmlinuz; '
DESKWIN_PROBE = (DESK_KERNEL + 'a={accel}; rm -f /tmp/tcn-$a.log; qemu-system-x86_64 -machine q35,accel=$a '
                 '$([ $a = kvm ] && echo -cpu host) -m 512 -nodefaults -no-user-config -display none '
                 '-serial file:/tmp/tcn-$a.log -kernel $k '
                 '-append "console=ttyS0 earlyprintk=serial,ttyS0 panic=1" -no-reboot >/dev/null 2>&1 & q=$!; '
                 'n=0; while [ $n -lt 45 ] && kill -0 $q 2>/dev/null && [ ! -s /tmp/tcn-$a.log ]; do sleep 1; '
                 'n=$((n+1)); done; [ -s /tmp/tcn-$a.log ] && sleep 2; kill $q 2>/dev/null; wait $q 2>/dev/null; '
                 'echo "--- third level, $a: $(wc -c < /tmp/tcn-$a.log 2>/dev/null || echo 0) bytes in $n s"; '
                 'head -c 400 /tmp/tcn-$a.log 2>/dev/null; echo')
DESKWIN_SYSTEM = DESK_KERNEL + 'test -e $k && echo system-ready'


def third_level(p):
    """The third-level try (DESKWIN_PROBE): KVM, then without it only when KVM printed nothing. Returns (KVM works,
    the tries' text); KVM works is None when the desks' system never came into memory (nothing to try)."""
    if not tclib.wait_for(lambda: 'system-ready' in p.sh(DESKWIN_SYSTEM, 30), 180 * p.factor, 5):
        return None, '--- third level: the desks\' system was not in memory in time; not tried'
    out = p.sh(DESKWIN_PROBE.format(accel='kvm'), 90)
    if re.search(r'third level, kvm: [1-9][0-9]* bytes', out):
        return True, out
    return False, out + '\n' + p.sh(DESKWIN_PROBE.format(accel='tcg'), 90)


def mode_info(out):
    """The mode as thinclient-host-mode.service wrote it (mode.json), from DESKWIN_SHELL's "mode=" line; None when the
    line is missing, empty or not JSON."""
    found = re.search(r'^mode=(.*)$', out, re.M)
    if not found or not found.group(1).strip():
        return None
    try:
        info = json.loads(found.group(1))
    except ValueError:
        return None
    return info if isinstance(info, dict) else None


def wanted_desks(info):
    """The desks this host starts (mode.json's "desks": 1 on a host under host.second_desk_memory_gb, owner
    21 December 2026), or None when the mode does not say."""
    desks = (info or {}).get('desks')
    return desks if isinstance(desks, int) and not isinstance(desks, bool) and desks >= 1 else None


def desk_states(state):
    """{desk: its state in thinclient-host report} ("desk 1: running; monitor ...")."""
    return {int(n): word for n, word in re.findall(r'^desk (\d+): (\w+)', state, re.M)}


def unit_states(state):
    """{"desk1"/"desk2"/"screen": systemctl is-active} from DESKWIN_STATE's "units:" line."""
    found = re.search(r'^units:(.*)$', state, re.M)
    return dict(re.findall(r'(\w+)=(\S*)', found.group(1))) if found else {}


def desks_settled(state, wanted):
    """'up' when desks 1..wanted all say "running", 'failed' when they all say "failed" (the host gave up on them:
    its unit's start limit), else None (still waiting)."""
    states = desk_states(state)
    got = [states.get(d) for d in range(1, wanted + 1)]
    if all(g == 'running' for g in got):
        return 'up'
    if all(g == 'failed' for g in got):
        return 'failed'
    return None


def desks_up(p, case, wanted=2):
    """After the stand-in for the PC's own set-up: wait until desks 1..wanted say "running" (their first page is up),
    at most DESKWIN_UP_S; wanted is the desks the host starts (mode.json's "desks": an 8 GB host starts desk 1 only,
    owner 21 December 2026). Ends early once they all run or all failed. Returns (up, last state text, the
    third-level try's text).

    P306: the third-level try runs first. When this virtual PC cannot run a VM with KVM (the build VM's case: the
    virtual PC is itself a VM in it), no desk can reach its first page here, so the wait of DESKWIN_UP_S (720 s with
    the factor, all of it spent on 20 December 2026) is not made: the state is read once and the result is "not run,
    checked on a real PC", as before. When KVM works there, the wait is as before."""
    p.sh(DESKWIN_SETUP, 30)
    kvm, probe = third_level(p)
    if kvm is False:
        return False, p.sh(DESKWIN_STATE, 60), probe
    end, state = time.monotonic() + DESKWIN_UP_S * p.factor, ''
    while time.monotonic() < end:
        time.sleep(15)
        state = p.sh(DESKWIN_STATE, 60)
        settled = desks_settled(state, wanted)
        if settled:
            return settled == 'up', state, probe
    return False, state, probe


# A monitor port no desk has (owner, 22 December 2026, Table 3, option B): the host screen's "spare" bar
# (tchost.sway_config) covers it, black, with one centred line from its status command (thinclient-host spare WIDTH
# KIND GB). On an 8 GB host (desk 1 only, under host.second_desk_memory_gb) that line is TEXT_NO_SECOND_DESK.
SPARE_GB = 16       # host.second_desk_memory_gb's default (tcsettings): the virtual PC keeps no settings of its own
SPARE_WAIT_S = 90   # the host screen draws it as soon as it is up; read again until then
# What the PC has for it: the bar's outputs in the host screen's configuration, its status command running (swaybar
# starts it), the outputs sway drives, and the host screen's unit
SPARE_STATE = ('echo "spare_bar=$(awk \'/id spare/{f=1} f&&/^  output /{printf \"%s \", $2} f&&/^}/{exit}\' '
               '/run/thinclient/host/sway.config 2>/dev/null)"; '
               'echo "spare_cmd=$(pgrep -af "thinclient-host [s]pare" 2>/dev/null | head -1 | sed "s/^[0-9]* //")"; '
               'echo "outputs=$(swaymsg -s /run/thinclient-host-screen/ipc.sock -t get_outputs -r 2>/dev/null | '
               'python3 -c "import json, sys; print(\' \'.join(o[\'name\'] + \'=\' + (\'on\' if o.get(\'active\') '
               'and o.get(\'power\', True) else \'off\') for o in json.load(sys.stdin)))" 2>/dev/null)"; '
               'echo "screen=$(systemctl is-active thinclient-host-screen.service)"')
SPARE_READING = ('--- spare reading (monitor 2)', '--- end of the spare reading')


def host_texts(source=MODULE):
    """The host screen's agreed texts for a monitor no desk has, read from tchost.py (never copied)."""
    h = tclib.py_constants(os.path.join(source, 'rootfs/usr/local/lib/thinclient/tchost.py'))
    return {'NO_SECOND_DESK': h['TEXT_NO_SECOND_DESK'].format(gb=SPARE_GB), 'ALL_DESKS': h['TEXT_ALL_DESKS']}


def spare_want(info, texts):
    """(the text a monitor port no desk has shows, why) on a host; (None, why there is none to check)."""
    if info is None:
        return None, 'the mode line (mode.json) is missing'
    if info.get('mode') != 'host':
        return None, f"not a host ({info.get('mode', '?')})"
    if info.get('memory_held'):
        return texts['NO_SECOND_DESK'], 'desk 1 only by memory'
    desks = wanted_desks(info)
    if desks and int(info.get('connected') or 0) > desks:
        return texts['ALL_DESKS'], 'it runs all the desks it can'
    return None, 'every connected monitor has a desk'


def spare_reading(out):
    """The reading of monitor 2 that _host_check kept in its output; None when it read none."""
    found = re.search(re.escape(SPARE_READING[0]) + r'\n(.*?)\n?' + re.escape(SPARE_READING[1]), out, re.S)
    return found.group(1) if found else None


def spare_facts(out):
    """SPARE_STATE in one line: the spare bar's outputs, its status command, the outputs sway drives, the screen."""
    got = dict(re.findall(r'^(spare_bar|spare_cmd|outputs|screen)=(.*)$', out, re.M))
    bar, cmd = got.get('spare_bar', '').strip(), got.get('spare_cmd', '').strip()
    outputs, screen = got.get('outputs', '').strip(), got.get('screen', '').strip()
    return (f"spare bar: {('on ' + bar) if bar else 'none in the host screen configuration'}; its text command: "
            f"{'running' if cmd else 'not running'}; outputs sway drives: {outputs or 'not read'}"
            f"; host screen: {screen or 'not read'}")


def spare_result(out, texts, case):
    """The "CASE spare screen" line: (result, text). PASS only when monitor 2's reading shows the agreed text."""
    info = mode_info(out)
    if info is None:
        return LOOK, (f'the mode line (mode.json) is missing in {case}.txt: which text monitor 2 should show is not '
                      'known')
    want, why = spare_want(info, texts)
    if want is None:
        return NOT_RUN, f'nothing to check on monitor 2: {why}'
    seen = spare_reading(out)
    if seen is None:
        return FAIL, f'monitor 2 was not read ({why}); {spare_facts(out)} ({case}.txt)'
    if tclib.ocr_match(seen, [want])[0]:
        return PASS, f'monitor 2 shows "{want}" ({why}; shots/{case}-spare.png)'
    short = ' '.join(seen.split())[:120] or 'nothing (a plain screen)'
    return FAIL, (f'monitor 2 does not show "{want}" ({why}): read "{short}"; {spare_facts(out)} '
                  f'(shots/{case}-spare.png, {case}.txt)')


def _spare_check(run, p, info):
    """Monitor 2 of a host: screenshots of the second output, read until it shows the agreed text (SPARE_WAIT_S),
    then what the PC has for it (SPARE_STATE). Returns the text for _host_check's output ('' when nothing to check)."""
    want, _ = spare_want(info, host_texts(run.source))
    if want is None:
        return ''
    seen = ['']

    def check():
        p.shot('spare', head=1)
        seen[0] = p.read_screen('spare', shoot=False)
        return tclib.ocr_match(seen[0], [want])[0]
    with contextlib.suppress(Exception):
        tclib.wait_for(check, SPARE_WAIT_S * p.factor, 5)
    text = f'{SPARE_READING[0]}\n{seen[0].strip()}\n{SPARE_READING[1]}'
    with contextlib.suppress(RuntimeError):
        text += '\n' + p.sh(SPARE_STATE, 60)
    return text


def _host_check(run, p, case, spare=False):
    """On a started PC: what it decided about desks (DESKWIN_SHELL, DESKWIN_DIAG); on a host, the stand-in for the
    PC's own set-up, the desks it starts (mode.json's "desks"), their state and both monitors' shots; with spare, also
    the reading of monitor 2 when no desk has it (_spare_check). Returns (out, up, state); up is None on no host."""
    out = p.sh(DESKWIN_SHELL, 240)
    with contextlib.suppress(RuntimeError):
        out += '\n' + p.sh(DESKWIN_DIAG, 120)
    up, state = None, ''
    if re.search(r'^host=yes', out, re.M):
        t0 = time.monotonic()
        info = mode_info(out)
        # no mode line: wait for desk 1 only (the result says "needs a look" either way)
        up, state, probe = desks_up(p, case, wanted_desks(info) or 1)
        p.shot('desks')                       # the first monitor: desk 1
        with contextlib.suppress(Exception):
            p.shot('desks-2', head=1)         # the second monitor: desk 2, or no desk
        state += f'\nwaited {round(time.monotonic() - t0)} s'
        out += '\n--- desks after the stand-in for the PC\'s own set-up\n' + state
        if spare and info is not None:
            out += '\n' + _spare_check(run, p, info)
        if not up:   # what each desk's own console said (a virtual PC's test image keeps it in a file)
            with contextlib.suppress(RuntimeError):
                out += '\n' + p.sh('for n in 1 2; do echo "--- desk $n console"; '
                                   'ls -l /run/thinclient/host/desk$n-console.log 2>&1; '
                                   'tail -c 3000 /run/thinclient/host/desk$n-console.log 2>&1; done; '
                                   'echo "--- desk processes"; for q in $(pgrep -f thinclient-desk-); do '
                                   'ps -o pid,etime,time,pcpu,rss,comm -p $q | tail -1; done; '
                                   'echo "--- kvm"; dmesg 2>/dev/null | grep -i -E "kvm|svm|vmx|nested" | tail -8; '
                                   'journalctl -b --no-pager -u "thinclient-desk@*" 2>&1 | tail -12', 90)
                out += '\n' + probe
    return out, up, state


HELD_BY_MEMORY = 'desk 2 held back by memory (host.second_desk_memory_gb, owner 21 Dec)'


def desks_up_result(out, up, state, case):
    """The "CASE desks up" line: (result, text). The desks the host starts come from mode.json ("desks"); on a host
    under host.second_desk_memory_gb (reason "desk 1 only ...", owner 21 December 2026) desk 1 runs and desk 2's unit
    must stay inactive."""
    lines = '; '.join(ln.strip() for ln in state.splitlines() if ln.strip())
    tail = f"{lines[:300]} (shots/{case}-desks.png, shots/{case}-desks-2.png; {case}.txt)"
    info = mode_info(out)
    desks = wanted_desks(info)
    if desks is None:
        return LOOK, (f"the mode line (mode.json) {'is missing' if info is None else 'has no desks count'}: the "
                      f"desks this host starts are not known; desk 1 {'running' if up else 'not running'}: {tail}")
    # The virtual PC is itself a VM in the build VM, so a desk is a third level of virtualisation. When a VM with
    # KVM prints nothing there while the same kernel without KVM starts, the desks' first page cannot be reached
    # on this machine (measured 20 December 2026; without KVM a desk took about 20 minutes to its service manager,
    # which then gave up): not run here, checked on a real PC.
    third = (not up and re.search(r'third level, kvm: 0 bytes', out)
             and re.search(r'third level, tcg: [1-9][0-9]* bytes', out))
    third_text = ("this virtual PC cannot run a VM with KVM itself (a third level of virtualisation: with KVM no "
                  "output in 45 s, without KVM it starts), so the desks' first page is checked on a real PC")
    if desks < 2 and str(info.get('reason', '')).startswith('desk 1 only'):
        desk2 = unit_states(state).get('desk2') or 'not read'
        if desk2 != 'inactive':
            return FAIL, (f"desk 2 should be held back by memory ({info.get('reason')}), but thinclient-desk@2 is "
                          f"{desk2}: {tail}")
        if up:
            return PASS, f'desk 1 running; {HELD_BY_MEMORY}'
        if third:
            return NOT_RUN, f'{HELD_BY_MEMORY}; desk 1: {third_text}; {tail}'
        return FAIL, f'{HELD_BY_MEMORY}, but desk 1 is not running after the stand-in for the PC\'s own set-up: {tail}'
    which = 'desk 1' if desks == 1 else f'desks 1 to {desks}'
    if up:
        return PASS, f'{which} running after the stand-in for the PC\'s own set-up: {tail}'
    if third:
        return NOT_RUN, f'{which} not running after the stand-in for the PC\'s own set-up; {third_text}; {tail}'
    return FAIL, f'{which} not running after the stand-in for the PC\'s own set-up: {tail}'


def _desks_results(run, case, out, up, state):
    """The "CASE desks" and "CASE desks up" result lines from _host_check's output."""
    host = re.search(r'^host=yes', out, re.M)
    why = re.search(r'"reason":\s*"([^"]*)"', out)
    facts = ' '.join(re.findall(r'^(kvm=\S+|mem_mb=\S+|cpus=\S+)', out, re.M))
    run.result(f'{case} desks', PASS if host else FAIL,
               f"{'host: desks run' if host else 'native, no desks'}"
               f"{': ' + why.group(1) if why else ''} ({facts})")
    if up is not None:
        run.result(f'{case} desks up', *desks_up_result(out, up, state, case))


def desk_windows(run, case='desk-windows'):
    """A PC with Windows and the thin client that could run desks (UEFI, Secure Boot, TPM, 8 GB, 4 processors, graphics
    with two outputs): install next to (stand-in) Windows, then start the installed thin client from the PC's own disk
    (systemd-boot; its entries and slots on TC_DATA, the XBOOTLDR partition, where the add-on is laid on too). Checks
    the start (the desktop route, systemd-boot, the add-on), then that the PC runs one desk (owner, 23 December 2026:
    no desks next to Windows; thinclient-host: native, "next to Windows: one desk")."""
    mem = int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192))
    p = run.pc(case, case, 'uefi', 'stick', f'{case}-disk', memory_mb=mem)
    p.pc.cpus, p.pc.heads, p.kind, p.extra_kind = 4, 2, 'win', '-'
    p.make_disks()
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, f'no Install line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    if last != 'done' or 'TC_DATA' not in labels:
        run.result(case, FAIL, f"install next to Windows: last screen {last}; disk now: {' '.join(labels)}")
        return
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, f"installed next to Windows ({' '.join(labels)}), but it did not start in 15 min "
                                   f"(add-on: {p.addon_report or '?'})")
            return
        out, up, state = _host_check(run, p, case)
    finally:
        p.off()
    with open(os.path.join(run.work, f'{case}.txt'), 'w') as f:
        f.write(out + '\n')
    started = ('tc_route=desktop' in out and 'tc_loader=sdboot' in out and 'addon=test add-on' in out)
    run.result(case, PASS if started else FAIL,
               f"next to Windows ({' '.join(labels)}): " + ('started from TC_DATA through systemd-boot with the add-on'
                                                             if started else 'start not as expected')
               + f'; {case}.txt')
    host = re.search(r'^host=yes', out, re.M)
    why = re.search(r'"reason":\s*"([^"]*)"', out)
    one = not host and why and why.group(1).startswith('next to Windows: one desk')
    run.result(f'{case} desks', PASS if one else FAIL,
               ('one desk, as agreed: ' if one else 'not the agreed one desk: ')
               + (f"{'host' if host else 'native'}{': ' + why.group(1) if why else ''}"))


def hpc_pc(run, case='hpc'):
    """P295's multi-desk PC, built in (TC_HPC_CMD not set): a full-size PC with only the thin client (UEFI, 8 GB
    (TC_DESKWIN_MEMORY_MB), 4 processors, graphics with two outputs), started from its own disk with this version
    installed (the primed disk). Checks that it starts with the add-on, then what it decides about desks (host or
    native, and why) and, on a host, the desks it starts (mode.json's "desks"). With 8 GB that is desk 1 only (owner,
    21 December 2026: "if 8gb, one desk and one buildvm with the desk priority rule, if 16gb, second desk is
    available"; host.second_desk_memory_gb, 16 by default): desk 1 must come up and thinclient-desk@2 stay inactive (as
    desk-windows: a third level of virtualisation is "not run" here, checked on a real PC). Monitor 2 then has no desk
    and must show "A second desk needs 16 GB of memory in this PC. Ask IT." (owner, 22 December 2026; the "spare"
    bar), read from a screenshot of the second output ("hpc spare screen")."""
    mem = int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192))
    p = run.pc(case, case, 'uefi', 'disk', f'{case}-disk', memory_mb=mem)
    p.pc.cpus, p.pc.heads, p.kind, p.extra_kind = 4, 2, 'tc-new', '-'
    p.make_disks()
    p.start()
    out = ''
    try:
        if not p.wait(marker('shell'), 900, count=1):
            run.result(case, FAIL, f"the full-size PC did not start from its own disk in 15 min "
                                   f"(add-on: {p.addon_report or '?'})")
            return
        out, up, state = _host_check(run, p, case, spare=True)
    finally:
        p.off()
        with open(os.path.join(run.work, f'{case}.txt'), 'w') as f:
            f.write(out + '\n')
    started = 'addon=test add-on' in out
    run.result(case, PASS if started else FAIL,
               ('started from its own disk with the add-on' if started else 'start not as expected') + f'; {case}.txt')
    _desks_results(run, case, out, up, state)
    run.result(f'{case} spare screen', *spare_result(out, host_texts(run.source), case))


def reset_old(run, case='reset-old'):
    """"Reset the installed thin client" from the stick, on a PC with an older install (TC_OLD_P296_VERSION_DIR, primed
    with a good start): RESET typed, the Done screen, then the PC from its own disk does the reset at its start (its
    log says the company was removed, the reset mark is gone). An older version that does not know the mark gets this
    stick's version first (the Done text then says the PC restarts twice): its restarts are followed here."""
    p = _pc(run, case, 'uefi', 'stick', 'tc-staged')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['RESET_INSTALLED'], 120, 'menu')):
            run.result(case, FAIL, f'no Reset line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['RESET_INSTALLED'], SCREEN['reset_word'][0], 'menu')
        if not p.wait_screen(SCREEN['reset_word'][0], 60, 'ask'):
            run.result(case, FAIL, f'no RESET question (shots/{case}-ask.png)')
            return
        p.type('RESET')
        if not p.wait_screen(SCREEN['reset_done'][0], 900, 'done'):
            run.result(case, FAIL, f'no Done screen in 15 min (shots/{case}-done.png)')
            return
        done = tclib.one_line(p.read_screen('done-text'))
        twice = 'restarted twice' in done.lower()
    finally:
        p.off()
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        removed = p.wait(r'reset: the company was removed', 900)
        if not removed and twice and p.wait(r'reboot: Restarting system', 60):
            p.off()   # the new version's line, written at that start, gets the add-on (as in the update case)
            p.start()
            removed = p.wait(r'reset: the company was removed', 900)
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, f"the PC did not start after the reset; console: "
                                   f"{'company removed' if removed else 'no reset line'}")
            return
        out = p.sh('cat /run/live/medium/version 2>/dev/null || cat /usr/lib/thinclient/version; '
                   'journalctl -b --no-pager | grep -m2 "reset: "; d=$(mktemp -d); '
                   'mount -o ro "$(python3 -c \'import sys; sys.path.insert(0, "/usr/local/lib/thinclient"); '
                   'import tcown; print(tcown.own_partition("TC_DATA"))\')" "$d" 2>/dev/null && '
                   '{ ls "$d" | grep -E "^reset-" | sed "s/^/TC_DATA: /"; umount "$d"; }', 60)
    finally:
        p.off()
    mark_gone = 'TC_DATA: reset-requested' not in out
    ok = bool(removed) and mark_gone
    run.result(case, PASS if ok else FAIL,
               f"Done screen: {'restarts twice' if twice else 'this start'}; console: "
               f"{'company removed' if removed else 'no reset line'}; reset mark {'gone' if mark_gone else 'STILL THERE'}; "
               f"{tclib.one_line(out)[:200]} (shots/{case}-done.png)")


def bootscreen_windows(run, case='bootscreen-windows'):
    """The 5-second screen next to another system (owner's texts, 20 December 2026): install next to (stand-in) Windows,
    then from the PC's own disk with no firmware variables: systemd-boot's screen shows "Thin client", "Windows", "Reset
    this thin client" and "Make a new stick", from the first start after the install (21 December 2026);
    no key starts the thin client without our menu; Down and Enter start Windows (the stand-in's loader: no thin-client
    kernel starts); Enter on "Thin client" starts the thin client without our menu."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, f'no Install line (shots/{case}-menu.png)')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    if last != 'done' or 'TC_DATA' not in labels:
        run.result(case, FAIL, f"install next to Windows: last screen {last}; disk now: {' '.join(labels)}")
        return
    p.del_fw_vars()
    p.pc.boot = 'disk'
    thin, win = run.texts['THIN'], run.texts['WINDOWS']

    # 0. the first start after the install: since 21 December 2026 the installer writes the whole list (the thin
    # client's line with its number, the two tools; Windows' line from the bundle), so this start shows the four lines
    # before the thin client has ever run (before, the tools came from the running thin client's sd_sync)
    p.start()
    try:
        # P306: the Windows line, or the image check that comes after the screen would have been shown: once that is
        # on the console no screen comes at this start (before: 180 s waited for a line that could no longer come)
        got = p.wait(re.escape(win) + r'|Image check, slot', 120)
        first = got if got and win in got else None
        if first:
            # systemd-boot draws its lines one by one, the serial console with them: the screenshot waits for the last
            # line (round 20261221-1354dea: read after "Windows" only, the shot held two lines and no countdown yet)
            p.wait(re.escape(run.texts['MAKESTICK']), 5)
            ok, report = p.screen_check('first', GRUB_LIST(run.texts), [run.texts['HEAD_DISK'], run.texts['HEAD_STICK']])
            why = '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'all lines as agreed'
            tools = [t for t in (run.texts['RESET_HERE'], run.texts['MAKESTICK']) if p.console.find(re.escape(t), p.mark)]
            run.result(f'{case} first start', tclib.judge(True, ok),
                       f'the 5-second screen at the first start after the install: {why}; console: '
                       f"{' and '.join(tools) or 'no tool line'} (shots/{case}-first.png)")
        else:
            run.result(f'{case} first start', FAIL,
                       'no 5-second screen at the first start after the install (no Windows line in 120 s)')
        if not first:
            p.wait(marker('kiosk'), 300)
            # its menu files are written by the good mark (thinclient-stick-good: sd_sync, the GRUB menu files), a
            # minute after the kiosk is up: waited for by its own line (before: a fixed 30 s, too short for that)
            p.wait(marker('slot_good'), 120)
    finally:
        p.off()
    # 1. no key: the screen (read while its 5 s run; systemd-boot draws its entries on the serial console too), then
    # the thin client without our menu
    p.start()
    try:
        seen = p.wait(re.escape(win), 120)
        if seen:   # the last line drawn, as at the first start
            p.wait(re.escape(run.texts['MAKESTICK']), 5)
        # P313 (owner, 20 December 2026): "every start shows Thin client (v1.N), Windows, Reset this thin client, Make
        # a new stick" (before 21 December 2026 this case wanted Thin client and Windows only, and no Reset line)
        ok, report = p.screen_check('screen', GRUB_LIST(run.texts), [run.texts['HEAD_DISK'], run.texts['HEAD_STICK']])
        why = '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'all lines as agreed'
        run.result(f'{case} screen', tclib.judge(bool(seen), ok),
                   f"console: {'Windows line seen' if seen else 'no Windows line in 120 s'}; screen: {why} "
                   f"(shots/{case}-screen.png)")
        k = started_then(p, marker('kiosk'), 300)
        menu_opened = p.console.find(marker('menu_opens'), p.mark)
        run.result(f'{case} no key', PASS if k and not menu_opened else FAIL,
                   f"{'kiosk started' if k else 'no kiosk in 300 s'}; {'OUR MENU OPENED' if menu_opened else 'no menu'}")
    finally:
        p.off()
    # 2. Down and Enter: Windows
    p.start()
    try:
        if p.wait(re.escape(win), 120):
            p.keys('down', 'ret')
            time.sleep(1)
            p.shot('windows-picked')
            # P306: the stand-in Windows loader cannot start; the firmware then tries the next entries and stops with
            # "No bootable option or device was found" (it waits for a key there): from that line on no thin client
            # can start without a key, so the wait ends 10 s after it, not at 90 s
            linux = p.wait(marker('verified') + r'|Linux version|' + FIRMWARE_GAVE_UP, 90)
            if linux and re.search(FIRMWARE_GAVE_UP, linux):
                time.sleep(10)
                linux = p.console.find(marker('verified') + r'|Linux version', p.mark)
            p.shot('windows-after')
            run.result(f'{case} Windows', PASS if not linux else FAIL,
                       ('no thin-client start in 90 s after Down and Enter (the stand-in Windows loader is a '
                        'placeholder file: the firmware cannot start it)' if not linux else
                        'the thin client started after Down and Enter') + f' (shots/{case}-windows-after.png)')
        else:
            run.result(f'{case} Windows', FAIL, 'no Windows line on the console in 120 s')
    finally:
        p.off()
    # 3. Enter on "Thin client"
    p.start()
    try:
        if p.wait(re.escape(win), 120):
            p.keys('ret')
            k = started_then(p, marker('kiosk'), 300)
            menu_opened = p.console.find(marker('menu_opens'), p.mark)
            run.result(f'{case} Enter', PASS if k and not menu_opened else FAIL,
                       f"{'kiosk started' if k else 'no kiosk in 300 s'}; "
                       f"{'OUR MENU OPENED' if menu_opened else 'no menu'}")
        else:
            run.result(f'{case} Enter', FAIL, 'no Windows line on the console in 120 s')
    finally:
        p.off()


SNAKEOIL = ('ssl-cert-snake' 'oil')   # ssl-cert's placeholder TLS key and certificate


def no_snakeoil(run, case='no-snakeoil'):
    """No placeholder TLS key in the image: the running system (stick on a blank PC) has neither ssl-cert's
    placeholder key nor its certificate. Only names are listed, never a file's content."""
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        out = p.sh(f'find /etc/ssl -name "{SNAKEOIL}*" 2>/dev/null | sed "s/^/found: /"; echo "end of list"', 60)
    finally:
        p.off()
    found = [ln for ln in out.splitlines() if ln.startswith('found: ')]
    listed = 'end of list' in out
    run.result(case, PASS if listed and not found else FAIL,
               ('none under /etc/ssl' if not found else ', '.join(found)) if listed else 'no answer from the test shell')

def usb_block(run, case='usb-block'):
    """P309: a second USB stick is blocked while the system's own stick works. The PC starts from a stick with an
    extra USB stick plugged in; in the running system only one USB disk is seen (the system's), the extra stick's
    interface is not authorized, and the report lists it as mass storage."""
    p = _pc(run, case, 'uefi', 'stick', 'blank', 'blank')
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        out = p.sh('sleep 5; echo "usb disks: $(lsblk -dno TRAN | grep -c usb)"; findmnt -no SOURCE /run/live/medium; '
                   '/usr/local/sbin/thinclient-usb report; echo "end of report"', 90)
    finally:
        p.off()
    disks = re.search(r'usb disks: (\d+)', out)
    blocked = 'mass storage' in out and 'blocked in this start: 1' in out
    ok = disks is not None and disks.group(1) == '1' and blocked and 'end of report' in out
    run.result(case, PASS if ok else FAIL, f"USB disks seen: {disks.group(1) if disks else '?'} (want 1, the system's); "
               f"extra stick {'listed as blocked' if blocked else 'not listed as blocked'}")


def biosinstall(run, case='bios-install-title'):
    p = _pc(run, case, 'bios', 'stick', 'blank')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        up = p.wait_screen('Install the thin client', 120, 'screen')
        ok = up and p.screen_check('screen', ['Install the thin client'], [run.texts['ERASE']], shoot=False)[0]
        run.result(case, PASS if ok else FAIL, f'shots/{case}-screen.png')
    finally:
        p.off()


def eraseheading(run, case='erase-uefi-heading'):
    """A real erase from the stick on a used UEFI disk, then the same PC from its own disk: at that first start the
    loader shows the whole list (P313, owner, 20 December 2026): "Thin client (v1.N)", "Reset this thin client",
    "Make a new stick", and no "Started from" line (P296's one line, replaced)."""
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    p.del_fw_vars()
    p.pc.boot = 'disk'
    p.start()
    try:
        t = run.texts
        got = (p.wait(re.escape(t['MAKESTICK']), 180) or '').strip()
        ok = (bool(re.search(LIST_THIN, got)) and t['RESET_HERE'] in got and t['MAKESTICK'] in got
              and 'Started from' not in got)
        run.result(case, PASS if ok else FAIL, f"first start shows: {got or 'nothing'}")
    finally:
        p.off()


def eraseabort(run, case='erase-abort'):
    """The second ERASE answered wrongly: "Stopped. Nothing was changed." and the disk keeps what it had."""
    p = _pc(run, case, 'bios', 'stick', 'mbrwin')
    before = p.labels()
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        answer_prompts(p, 'step', 600, answers={('erase', 2): 'ERASD'})
        stopped = p.wait_screen(SCREEN['stopped'][0], 120, 'stopped')
    finally:
        p.off()
    after = p.labels()
    ok = stopped and before == after
    run.result(case, PASS if ok else FAIL, f"'Stopped' seen: {'yes' if stopped else 'no'}; disk before "
               f"{' '.join(before)} after {' '.join(after)}")


def install_texts(run, case='install-texts'):
    p = _pc(run, case, 'uefi', 'stick', 'win')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['INSTALL_LINE'], 120, 'menu')):
            run.result(case, FAIL, 'no Install line')
            return
        _pick(p, run.texts['INSTALL_LINE'], SCREEN['disk_number'][0], 'menu')
        ok, rep = p.screen_check('disks', [SCREEN['has_windows'][0]], ['TC_DATA', '/dev/'])
        run.result('texts install disk list', PASS if ok else FAIL, '; '.join(rep))
        p.type('1')
        if p.wait_screen(SCREEN['data_words'][0], 240, 'plan'):
            ok, rep = p.screen_check('plan', [SCREEN['data_words'][0]], ['TC_DATA', 'TC_INSTALL'], shoot=False)
            run.result('texts install plan', PASS if ok else FAIL, '; '.join(rep))
        else:
            run.result('texts install plan', FAIL, f'plan screen not seen (shots/{case}-plan.png)')
    finally:
        p.off()   # nothing confirmed: nothing written


def erase_bios(run, case='erase-bios'):
    p = _pc(run, case, 'bios', 'stick', 'mbrwin')
    open_menu(p)
    try:
        if not (p.wait(marker('menu_opens'), 180) and p.wait_screen(run.texts['ERASE'], 120, 'menu')):
            run.result(case, FAIL, 'no Erase line')
            return
        _pick(p, run.texts['ERASE'], SCREEN['disk_number'][0], 'menu')
        last = answer_prompts(p, 'step', 1500)
    finally:
        p.off()
    labels = p.labels()
    run.result(case, PASS if 'TC_A' in labels else FAIL, f"last screen: {last}; disk now: {' '.join(labels)}")


# grub-space is about the hidden screen (an admin's boot_menu.seconds 0): Space there opens our menu. Since P313 the
# desktop's default wait is 5 s (build_desktop.sh --menu-seconds), so without menu_wait=0 GRUB showed its 5-second
# screen, where Space is the "Thin client" line's hotkey and starts the thin client without our menu, as agreed for
# that screen (desktop-grub.cfg, 20 December 2026); the case failed on 20 December 2026 for that reason. The shown
# screen is grub-enter's and grub-other's.
def GRUB_LIST(t):
    """The PC's own list next to another system (P313, owner 20 December 2026), in its order: on GRUB's screen shown
    for a wait and on systemd-boot's."""
    return [t['THIN'], t['WINDOWS'], t['RESET_HERE'], t['MAKESTICK']]


GRUBENVS = {'grub-nokey': 'slot=A', 'grub-space': 'slot=A menu_wait=0', 'grub-enter': 'slot=A menu_wait=30',
            'grub-other': 'slot=A menu_wait=20 menu_default=other'}


def grub(run, case):
    """An office desktop that still starts through GRUB; its wait and default from grubenv (written while off)."""
    p = _pc(run, case, 'uefi', 'disk', 'desktop-grub', grubenv=GRUBENVS[case])
    t = run.texts
    p.start()
    try:
        if case == 'grub-nokey':
            sh = p.wait(marker('shell'), 300)
            cl = p.sh('cat /proc/cmdline', 30) if sh else ''
            no = not p.console.find(marker('menu_opens'), p.mark)
            ok = 'tc_route=desktop' in cl and 'tc_menu=1' not in cl and bool(no)
            screen = p.screen_check('started', [], [t['HEAD_STICK'], t['MAKESTICK']])[0] if sh else False
            run.result(case, tclib.judge(ok, screen), f'command line: {tclib.one_line(cl)[:160]}')
        elif case == 'grub-enter':
            # a shown wait (menu_wait=30): GRUB's lines are "Thin client" and "Windows"; Enter on "Thin client" starts
            # the thin client without our menu (the 5-second screen, owner's texts of 20 December 2026; replaces
            # P296's "Enter on a shown line opens our menu" for any wait)
            # P313 (owner, 20 December 2026): the screen lists "Thin client (v1.N)", "Windows", "Reset this thin
            # client" and "Make a new stick" (GRUB's own lines since 21 December 2026, as systemd-boot's list)
            shown = p.wait_screen(t['THIN'], 90, 'grub')
            lines_ok, report = p.screen_check('grub', GRUB_LIST(t), [t['HEAD_DISK'], t['HEAD_STICK']], shoot=False)
            p.remark()
            p.keys('ret')
            k = started_then(p, marker('kiosk'), 300)
            menu_opened = p.console.find(marker('menu_opens'), p.mark)
            why = '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'all lines as agreed'
            run.result(case, tclib.judge(bool(shown and k and not menu_opened), lines_ok),
                       f"{'Thin client line read' if shown else 'no Thin client line in 90 s'}; "
                       f"{'kiosk started' if k else 'no kiosk in 300 s'}; "
                       f"{'OUR MENU OPENED' if menu_opened else 'no menu'}; screen: {why} (shots/{case}-grub.png)")
        elif case == 'grub-space':
            p.say(f"Space from the firmware line: {p.press_from_marker('spc', until=marker('menu_opens'))}")
            opened = p.wait(marker('menu_opens'), 240)
            if not opened:   # the screen as it is, so the shot the result names exists
                p.shot('menu')
            ok = bool(opened) and p.wait_screen(t['HEAD_DISK'], 120, 'menu') and \
                p.screen_check('menu', [t['HEAD_DISK'], t['THIN'], 'Windows', t['RESET_HERE'], t['MAKESTICK']],
                               [t['HEAD_STICK'], t['ERASE']], shoot=False)[0]
            run.result(case, tclib.judge(bool(opened), ok),
                       f"{'our menu opened' if opened else 'our menu did not open in 240 s'}; "
                       f"{'screen: all lines as agreed' if ok else 'screen: not as agreed'} (shots/{case}-menu.png)")
        else:   # grub-other: GRUB's highlighted (default) line must be Windows
            hl = ''
            for i in range(1, 30):
                txt = tclib.one_line(p.read_screen(f'grub{i}'))
                # the whole screen: GRUB draws its lines one by one and its countdown last (round 20261221-bdadd81: a
                # shot with "Thin client" and "Windows" only, no countdown yet, read as two lines missing)
                if re.search(r'Windows|Thin|Started', txt) and re.search(r'automatically', txt):
                    hl = txt
                    break
                time.sleep(1)
            seen = re.search(r'.{0,40}Windows.{0,20}', hl)
            # P313: the same four lines as any start, Windows the default (the admin's boot_menu.default "other")
            lines_ok, report = p.screen_check(f'grub{i}', GRUB_LIST(t), [t['HEAD_DISK']], shoot=False) if hl else \
                (False, [])
            why = '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'all lines as agreed'
            run.result(case, tclib.judge(bool(seen), lines_ok),
                       f"highlighted: '{(seen.group(0) if seen else hl)[:120]}'; screen: {why} (shots/{case}-grub{i}.png)")
    finally:
        p.off()


def owndev(run, case):
    """The own-device step: at a normal start it uses the loader's partition ID (result=own)."""
    fw, boot, disk, want = {'own-uefi-stick': ('uefi', 'stick', 'blank', 'sdboot'),
                            'own-uefi-disk': ('uefi', 'disk', 'tc-new', 'sdboot'),
                            'own-bios-stick': ('bios', 'stick', 'blank', 'grub')}[case]
    p = _pc(run, case, fw, boot, disk)
    p.start()
    try:
        if not p.wait(marker('shell'), 300):
            run.result(case, FAIL, 'the PC did not start in 300 s')
            return
        o = p.sh('cat /run/thinclient-own-device 2>&1', 30)
        ok = re.search(r'^result=own', o, re.M) and re.search(rf'^loader={want}', o, re.M)
        run.result(case, PASS if ok else FAIL, tclib.one_line(o))
    finally:
        p.off()


# ---------------------------------------------------------------------------------------------------- outside cases
def _external(run, case, key, resource=None, need_mb=0, mem_wait=None):
    """A case run by a command from the settings (private: it needs the test company, tunnels or a Windows PC).
    Exit 0 PASS, 4 not run, anything else FAIL; it may add its own lines to the results file.

    Locks (P306, 20 December 2026): never the build lock, which is for builds only (two rounds at once waited on it:
    the desk cases of one gave up behind the Windows case of the other). A case takes a lock only for the one thing it
    really shares with other runs on the machine: resource, a lock file TC_LOCK_DIR/RESOURCE.lock (the one Windows
    PC), waited for up to TC_RESOURCE_WAIT s; and with need_mb a virtual-PC place with the memory check, like every
    virtual-PC case (when memory is short the memory holder grows it, tclib.memhold)."""
    cmd = run.cfg.get(key, '')
    if not cmd:
        raise tclib.Missing(f'{key} is not set')
    run.wait_for_disk(case)
    problems = tclib.resource_problems(0, run.cfg['TC_WORK'], int(run.cfg['TC_DISK_LIMIT']))
    if problems:
        raise tclib.NotRun('; '.join(problems))
    env = dict(os.environ, TC_VERSION_DIR=run.version_dir, TC_VERSION=run.version, TC_RESULTS_FILE=run.results,
               TC_RUN_WORK=run.work)
    # the Windows test PC's settings for windows-case.sh (its folder, owner, snapshot, machine-wide lock)
    env.update({k: str(v) for k, v in run.cfg.items() if k.startswith('TC_WINVM_')})
    lockfd = None
    try:
        if resource:
            path = os.path.join(run.cfg['TC_LOCK_DIR'], f'{resource}.lock')
            wait_s = int(run.cfg.get('TC_RESOURCE_WAIT') or 3600)
            lockfd = tclib.try_lock(path)
            if lockfd is None:
                run.say(case, f'waiting for the {resource} (another run uses it)')
                lockfd = tclib.wait_for(lambda: tclib.try_lock(path), wait_s, 10)
            if not lockfd:
                raise tclib.NotRun(f'the {resource} was not free in {wait_s} s (lock {path})')
        place = run.place(case, need_mb, mem_wait) if need_mb else contextlib.nullcontext()
        with place:
            logf = os.path.join(run.work, f'{case}.log')
            with open(logf, 'w') as f:
                rc = subprocess.run(['bash', '-c', cmd], env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        if rc == 4:
            raise tclib.NotRun(f'{key} says it cannot run (log {logf})')
        run.result(case, PASS if rc == 0 else FAIL, f'exit {rc}; log {logf}')
    finally:
        if lockfd:
            os.close(lockfd)


# What the outside cases really share with other runs on the machine (P306): the Windows case the one Windows 11 PC
# (a lock of its own); the desk cases and the multi-desk PC only memory (a place with the memory check). The desk
# chroot works in the run's own folder (it used one fixed folder under TC_WORK, which two runs would have shared).
EXTERNAL_LOCKS = {'windows': 'windows-pc', 'desk-cases': None, 'hpc': None}


def desk(run):
    """The desk cases: the private case script (TC_DESKCASE) in a chroot of the image (KVM), in the run's own folder,
    on a virtual-PC place with TC_DESK_MEMORY_MB (default 4096) plus the margin."""
    script = run.cfg.get('TC_DESKCASE', '')
    if not script or not os.path.isfile(script):
        raise tclib.Missing('TC_DESKCASE is not set or missing')
    run.cfg.setdefault('TC_DESK_CMD', f'bash {os.path.join(HERE, "tc-round.sh")} desk-chroot')
    os.environ['TC_DESKCASE'] = script
    _external(run, 'desk-cases', 'TC_DESK_CMD', EXTERNAL_LOCKS['desk-cases'],
              need_mb=int(run.cfg.get('TC_DESK_MEMORY_MB') or 4096) + int(run.cfg['TC_MEM_MARGIN_MB']))


def hpc(run):
    """P295's multi-desk PC (8 GB): the configured command (TC_HPC_CMD, private), on a virtual-PC place with
    TC_BIG_PC_MEMORY_MB (the memory holder grows the machine's memory when it is short); without one, the built-in
    full-size PC (hpc_pc) on a virtual-PC place of its size."""
    if not run.cfg.get('TC_HPC_CMD', ''):
        with run.place('hpc', int(run.cfg.get('TC_DESKWIN_MEMORY_MB', 8192)) + int(run.cfg['TC_MEM_MARGIN_MB'])):
            hpc_pc(run)
        return
    _external(run, 'hpc', 'TC_HPC_CMD', EXTERNAL_LOCKS['hpc'], need_mb=int(run.cfg['TC_BIG_PC_MEMORY_MB']),
              mem_wait=int(run.cfg['TC_BIG_PC_WAIT']))


def windows(run):
    """The Windows 11 PC with BitLocker (install, BitLocker, remove): the configured command, holding the Windows PC's
    own lock (there is one such PC)."""
    _external(run, 'windows', 'TC_WINDOWS_CMD', EXTERNAL_LOCKS['windows'])


# name: (function, memory needed in MB or 'external')
def _need(run_cfg=None):
    return int((run_cfg or {}).get('TC_PC_MEMORY_MB', 2048)) + int((run_cfg or {}).get('TC_MEM_MARGIN_MB', 512))


NEED = _need()
CASES = {
    'q1-stick-start': (q1_stick_start, NEED),
    'q2-menu-uefi': (q2_menu_uefi, NEED),
    'q3-nokey-disk': (q3_nokey_disk, NEED),
    'addon-off': (addon_off, NEED),
    'nokey-stick': (nokey, NEED),
    'nokey-disk': (nokey, NEED),
    **{c: (untouched, NEED) for c in UNTOUCHED_STARTS},
    'later': (later, NEED), 'later-addon': (later, NEED),
    **{f'menu-{c}': (menu, NEED) for c in MENU_CASES},
    **{c: (early, NEED) for c in ('early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios')},
    'journal-disk': (journal, NEED),
    'journal-stick': (journal, NEED),
    'update': (update, NEED),
    # an older install from before the staged update (never noted staged_ok): the stick's two-restart route (P296 follow-up)
    'update-old': (lambda run, case: update(run, case, 'tc-old'), NEED),
    'install-full': (installfull, NEED),
    'bios-install-title': (biosinstall, NEED),
    'erase-uefi-heading': (eraseheading, NEED),
    'erase-abort': (eraseabort, NEED),
    'install-texts': (install_texts, NEED),
    'erase-bios': (erase_bios, NEED),
    **{c: (grub, NEED) for c in GRUBENVS},
    **{c: (owndev, NEED) for c in ('own-uefi-stick', 'own-uefi-disk', 'own-bios-stick')},
    'desk-windows': (desk_windows, 'big'),
    'reset-old': (reset_old, NEED),
    'bootscreen-windows': (bootscreen_windows, NEED),
    'no-snakeoil': (no_snakeoil, NEED),
    'usb-block': (usb_block, NEED),
    'desk-cases': (desk, 'external'),
    'hpc': (hpc, 'external'),
    'windows': (windows, 'external'),
    # the Browser (the Web app's window): its name, buttons, keys and the name over it, on a PC with 3 GB
    'browser': (lambda run, case: tcbrowser.browser(run, case, marker('shell'), marker('kiosk')),
                tcbrowser.MEMORY_MB + 512),
}
# Cases whose virtual PC has a memory of its own (MB), not TC_PC_MEMORY_MB: the place's check counts it plus the margin
OWN_MEMORY = {'browser': tcbrowser.MEMORY_MB}
# The names the tier table uses (tiers.json "cases"), as groups of the cases above.
GROUPS = {
    'quick': ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'untouched', 'later', 'later-addon'],
    'untouchedfull': ['untouched-many', 'untouched-release', 'untouched-gpu'],
    'menu': [f'menu-{c}' for c in MENU_CASES] + ['nokey-stick', 'nokey-disk'],
    'early': ['early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios'],
    'journal': ['journal-disk', 'journal-stick'],
    'update': ['update', 'update-old'],
    'installfull': ['install-full'],
    'biosinstall': ['bios-install-title'],
    'eraseheading': ['erase-uefi-heading'],
    'eraseabort': ['erase-abort'],
    'texts': ['install-texts', 'erase-bios'],
    'grub': list(GRUBENVS),
    'owndev': ['own-uefi-stick', 'own-uefi-disk', 'own-bios-stick'],
    'desk': ['desk-cases'],
    'deskwin': ['desk-windows'],
    'hpc': ['hpc'],
    'windows': ['windows'],
    'addonoff': ['addon-off'],
    'resetold': ['reset-old'],
    'bootscreen': ['bootscreen-windows'],
    'snakeoil': ['no-snakeoil'],
    'usbblock': ['usb-block'],
    'browser': ['browser'],
}
FULL_ORDER = ['untouched', 'later', 'later-addon', 'untouchedfull', 'menu', 'early', 'journal', 'update', 'resetold', 'bootscreen', 'snakeoil', 'usbblock', 'installfull', 'biosinstall',
              'eraseheading', 'eraseabort', 'texts', 'grub', 'owndev', 'addonoff', 'browser', 'desk', 'deskwin', 'hpc',
              'windows']


# What a case needs besides the machine (P306: without it the case is a FAIL naming it, unless TC_OPT_OUT names the
# case or its group): (setting, kind) with kind 'value' (set), 'file' (an existing file), 'stick' (a folder with
# stick.img), 'addon' (the test add-on in the version folder; the key is unused).
NEEDS = {
    'desk-cases': ('TC_DESKCASE', 'file'),
    'windows': ('TC_WINDOWS_CMD', 'value'),
    'update': ('TC_OLD_P296_VERSION_DIR', 'stick'),
    'update-old': ('TC_OLD_P296_VERSION_DIR', 'stick'),
    'reset-old': ('TC_OLD_P296_VERSION_DIR', 'stick'),
    'menu-stick-tc-newer': ('TC_OLD_VERSION_DIR', 'stick'),
    'addon-off': ('', 'addon'),
}

# Seconds per case when the work folder has no recorded time yet (TC_WORK/case-times.json, written at the end of every
# run): the full round of 20 December 2026 on the build VM, one virtual PC at a time; for the four slow cases the time
# expected after P306's cuts (desk-windows 997 s, early-disk-bios 945 s when it failed, bootscreen-windows ~500-576 s,
# grub-enter 471-512 s when it failed). Only used to split the cases over the runners.
DEFAULT_SECS = {
    'q1-stick-start': 61, 'q2-menu-uefi': 52, 'q3-nokey-disk': 176,
    'menu-disk-nostick': 160, 'menu-disk-stickin': 50, 'menu-stick-blank': 55, 'menu-stick-windows': 58,
    'menu-stick-tc-newer': 58, 'menu-stick-tc-same': 55, 'menu-bios-stick-blank': 43, 'menu-bios-stick-mbrwin': 43,
    'menu-bios-disk': 38, 'nokey-stick': 64, 'nokey-disk': 67,
    'untouched': 300, 'untouched-many': 1000, 'untouched-release': 200, 'untouched-gpu': 200,   # estimates (28 Dec)
    'later': 900, 'later-addon': 900,   # estimates (28 Dec): six starts; three starts with two waits for the switching off
    'early-stick-uefi': 135, 'early-stick-bios': 195, 'early-disk-uefi': 233, 'early-disk-bios': 275,
    'journal-disk': 284, 'journal-stick': 235, 'update': 372, 'install-full': 119, 'bios-install-title': 71,
    'erase-uefi-heading': 165, 'erase-abort': 100, 'install-texts': 66, 'erase-bios': 147,
    'grub-nokey': 43, 'grub-space': 43, 'grub-enter': 120, 'grub-other': 86,
    'own-uefi-stick': 47, 'own-uefi-disk': 163, 'own-bios-stick': 41,
    'desk-windows': 330, 'reset-old': 231, 'bootscreen-windows': 340, 'no-snakeoil': 45, 'usb-block': 60, 'addon-off': 46,
    'desk-cases': 194, 'hpc': 600, 'update-old': 210, 'windows': 900,
    'browser': 420,   # estimated (28 December 2026, not yet run): start ~90 s, stand-in ~60 s, the parts ~270 s
}
TIMES_FILE = 'case-times.json'
TARGET_MET = 'Target met: P306 step 3 is due (working-agreements rule).'


def recorded_secs(cfg):
    """Each case's last recorded time in this work folder, over the defaults."""
    secs = dict(DEFAULT_SECS)
    with contextlib.suppress(OSError, ValueError):
        with open(os.path.join(cfg['TC_WORK'], TIMES_FILE), encoding='utf-8') as f:
            secs.update({k: int(v) for k, v in json.load(f).items() if int(v) > 0})
    return secs


def save_secs(cfg, timings):
    """The times of the cases that ran (not the ones not run or opted out) kept for the next split."""
    path = os.path.join(cfg['TC_WORK'], TIMES_FILE)
    old = {}
    with contextlib.suppress(OSError, ValueError):
        with open(path, encoding='utf-8') as f:
            old = json.load(f)
    old.update({n: s for n, s, status in timings if status != NOT_RUN and s > 0})
    with contextlib.suppress(OSError):
        with open(path + '.new', 'w', encoding='utf-8') as f:
            json.dump(old, f, indent=1, sort_keys=True)
        os.replace(path + '.new', path)


def unit_secs(unit, secs):
    return sum(secs.get(c, 120) for c in unit)


def split_units(units, n, secs):
    """The units (lists of cases that stay together) over n runners, evenly by time: longest first, each to the runner
    with the least so far (ties: the lower number). Within a runner the longest unit runs first, so a long case does
    not start last. Returns n lists of units (some may be empty when there are fewer units than runners)."""
    plan, load = [[] for _ in range(n)], [0] * n
    for _, unit in sorted(enumerate(units), key=lambda iu: (-unit_secs(iu[1], secs), iu[0])):
        i = min(range(n), key=lambda k: (load[k], k))
        plan[i].append(unit)
        load[i] += unit_secs(unit, secs)
    return plan


def round_verdict(statuses, total_s, target_min):
    """The lines printed at the end of a full round (P306): its total time and, when it is within the target with no
    FAIL and nothing not run, the target line. statuses: (case, status) of this round's result lines."""
    fails = list(dict.fromkeys(c for c, s in statuses if s == FAIL))
    skipped = list(dict.fromkeys(c for c, s in statuses if s == NOT_RUN))
    looks = list(dict.fromkeys(c for c, s in statuses if s == LOOK))
    lines = [f'full round: {total_s // 60} min {total_s % 60} s (target {target_min} min)']
    if fails:
        lines.append(f'FAIL: {", ".join(fails)}')
    if skipped:
        lines.append(f'not run: {", ".join(skipped)}')
    if looks:
        lines.append(f'needs a look: {", ".join(looks)}')
    why = ([f'over the target by {round((total_s - target_min * 60) / 60, 1)} min'] if total_s > target_min * 60
           else []) + (['a FAIL'] if fails else []) + (['cases not run'] if skipped else [])
    lines.append(TARGET_MET if not why else 'Target not met: ' + ', '.join(why) + '.')
    return lines


def expand(names):
    out = []
    for n in names:
        for c in GROUPS.get(n, [n]):
            if c not in out:
                out.append(c)
    unknown = [c for c in out if c not in CASES]
    if unknown:
        raise SystemExit(f'unknown case: {", ".join(unknown)} (tccases.py list)')
    return out


def quick_cases(base=None, head='HEAD', extra=None):
    """The quick check's cases: Q1-Q3, and Q4: the cases the tier table adds for the files a change touches."""
    names = list(GROUPS['quick'])
    if base:
        import tiers
        d = tiers.decide(tiers.changed_files(base, head, cwd=os.path.join(MODULE, '..', '..')), tiers.load())
        print(f"tier: {d['tier']}; rows: {', '.join(d['rows']) or '-'}", flush=True)
        names += [c for c in d['cases'] if c not in GROUPS['quick'] + ['full']]
        if d['tier'] in ('full', 'full+release', 'base+full'):
            print('the table asks for the full round: the quick check alone does not clear this change', flush=True)
    names += list(extra or [])
    return expand(names)


def main(argv=None):
    ap = argparse.ArgumentParser(description='thin-client test cases (P303)')
    ap.add_argument('--config')
    sub = ap.add_subparsers(dest='cmd', required=True)
    q = sub.add_parser('quick')
    q.add_argument('version_dir')
    q.add_argument('--base')
    q.add_argument('--head', default='HEAD')
    q.add_argument('--cases', default='')
    f = sub.add_parser('full')
    f.add_argument('version_dir')
    f.add_argument('--skip', default='')
    r = sub.add_parser('run')
    r.add_argument('version_dir')
    r.add_argument('cases', nargs='+')
    sub.add_parser('list')
    for p in (q, f, r):
        p.add_argument('--runners', type=int, help='runners at once (default TC_RUNNERS, 2)')
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        for g, cs in GROUPS.items():
            print(f'{g}: {" ".join(cs)}')
        return 0
    cfg = tclib.load_config(a.config)
    if not cfg.get('TC_QEMU_IMAGE'):
        raise SystemExit('STOP: TC_QEMU_IMAGE is not set (tc-round.sh image)')
    global NEED
    NEED = _need(cfg)
    for k, (fn, need) in list(CASES.items()):
        if need not in ('external', 'big'):
            CASES[k] = (fn, NEED if k not in OWN_MEMORY else OWN_MEMORY[k] + int(cfg['TC_MEM_MARGIN_MB']))
    run = Run(cfg, a.version_dir)
    if a.cmd == 'quick':
        units = [[c] for c in quick_cases(a.base, a.head, [c for c in a.cases.split(',') if c])]
    elif a.cmd == 'full':
        units = full_units(set(expand([c for c in a.skip.split(',') if c])))
    else:
        units = run_units_of(a.cases)
    total = run.run_units(units, a.runners)
    for line in summary_lines(run, total, a.cmd == 'full'):
        print(line, flush=True)
    return 0


def full_units(skip=()):
    """The full round's units: its groups in order, without the skipped cases (a group left empty goes)."""
    units = [[c for c in expand([g]) if c not in skip] for g in FULL_ORDER]
    return [u for u in units if u]


def run_units_of(names):
    """`run`'s units: each name given (a group stays together on one runner), without repeats."""
    units, seen = [], set()
    for n in names:
        u = [c for c in expand([n]) if c not in seen]
        seen.update(u)
        if u:
            units.append(u)
    return units


def summary_lines(run, total, full=False):
    """This run's own counts (the results file also holds earlier runs of the version), what was not run or failed,
    by name, and at the end of a full round its time against the target (P306)."""
    counts = {s: 0 for s in tclib.STATUSES}
    for _, s in run.statuses:
        counts[s] += 1
    lines = ['this run: ' + ', '.join(f'{k} {v}' for k, v in counts.items()) + f' (results file {run.results})']
    if full:
        lines += round_verdict(run.statuses, total, int(run.cfg.get('TC_TARGET_MIN') or 50))
    else:
        for status in (FAIL, NOT_RUN):
            names = list(dict.fromkeys(c for c, s in run.statuses if s == status))
            if names:
                lines.append(f'{status}: {", ".join(names)}')
    return lines


if __name__ == '__main__':
    sys.exit(main())
