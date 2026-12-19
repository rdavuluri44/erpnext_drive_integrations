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
    'disk_number': ('number of the disk', 'rootfs/usr/local/sbin/thinclient-install'),
    'has_windows': ('has Windows', 'rootfs/usr/local/sbin/thinclient-install'),
    'data_words': ("the thin client's data", 'rootfs/usr/local/sbin/thinclient-install'),
    'take_out': ('Take the stick out', 'rootfs/usr/local/sbin/thinclient-install'),
    'stopped': ('Stopped. Nothing was changed', 'rootfs/usr/local/sbin/thinclient-erase-install'),
    'updating': ('Updating the installed thin client', 'rootfs/usr/local/sbin/thinclient-menu'),
    'update_done': ('The new version starts at the next restart', 'rootfs/usr/local/sbin/thinclient-menu'),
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
        'disk-nostick': ('uefi', 'disk', 'tc-new', '-', [H_D, t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                         [H_S, W, t['INSTALL_LINE'], t['UPDATE'], t['PLUGGED']]),
        'disk-stickin': ('uefi', 'disk', 'tc-new', 'newstick', [H_D, t['PLUGGED'], t['F12'], t['MAKESTICK']],
                         [H_S, t['UPDATE']]),
        'stick-blank': ('uefi', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], W, t['UPDATE']]),
        'stick-windows': ('uefi', 'stick', 'win', '-', [H_S, t['THIN_STICK'], W, t['CHECK'], t['INSTALL_LINE'],
                                                        t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        # an older install that never started with the staged unit: no Update line (P296, 19 December 2026: the line
        # shows only when the installed thin client noted staged_ok at a good start)
        'stick-tc-newer': ('uefi', 'stick', 'tc-old', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                            t['RESET_INSTALLED'], t['REMOVE_TC'], t['MAKESTICK']],
                           [t['INSTALL_LINE'], t['UPDATE']]),
        'stick-tc-same': ('uefi', 'stick', 'tc-new', '-', [H_S, t['THIN_STICK'], t['THIN_INSTALLED'], t['CHECK'],
                                                           t['RESET_INSTALLED'], t['REMOVE_TC'], t['MAKESTICK']],
                          [t['UPDATE']]),
        'bios-stick-blank': ('bios', 'stick', 'blank', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['INSTALL_LINE'],
                                                             t['MAKESTICK']], [t['THIN_INSTALLED'], t['UPDATE']]),
        'bios-stick-mbrwin': ('bios', 'stick', 'mbrwin', '-', [H_S, t['THIN_STICK'], t['CHECK'], t['MAKESTICK']],
                              [t['INSTALL_LINE'], t['UPDATE']]),
        'bios-disk': ('bios', 'disk', 'tc-new', '-', [H_D, t['THIN'], t['RESET_HERE'], t['MAKESTICK']],
                      [H_S, t['INSTALL_LINE'], t['PLUGGED']]),
    }
    fw, boot, disk, extra, plus, minus = specs[name]
    # "Erase this PC and install the thin client only": on a stick start when the PC's disk has something on it
    if boot == 'stick' and disk != 'blank':
        plus = plus + [t['ERASE']]
    else:
        minus = minus + [t['ERASE']]
    return fw, boot, disk, extra, plus, minus


MENU_CASES = ['disk-nostick', 'disk-stickin', 'stick-blank', 'stick-windows', 'stick-tc-newer', 'stick-tc-same',
              'bios-stick-blank', 'bios-stick-mbrwin', 'bios-disk']


# ---------------------------------------------------------------------------------------------------- one run
class Run:
    def __init__(self, cfg, version_dir):
        self.cfg = cfg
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
        self.source = cfg.get('TC_SOURCE') or MODULE
        self.texts = menu_texts(self.source)
        self.pool = tclib.LockPool(cfg['TC_LOCK_DIR'], cfg['TC_PLACES'])
        self.box = tcpc.Box(f"{cfg['TC_CONTAINER_PREFIX']}-{stamp.lower()}-{os.getpid()}", cfg['TC_QEMU_IMAGE'],
                            self.work, self.version_dir, cfg.get('TC_OLD_VERSION_DIR', ''),
                            cfg.get('TC_OLD_P296_VERSION_DIR', ''))
        self.prime_lock = threading.Lock()
        self.print_lock = threading.Lock()
        self.timings = []

    def say(self, case, msg):
        with self.print_lock:
            line = f'[{time.strftime("%H:%M:%S")}] {case}: {msg}'
            print(line, flush=True)
            with open(os.path.join(self.work, 'run.log'), 'a') as f:
                f.write(line + '\n')

    def result(self, case, status, detail=''):
        line = tclib.append_result(self.results, case, status, detail)
        self.say(case, line.split('\t', 2)[2].rstrip())

    # ---------------------------------------------------------------- the place, resources, memory
    @contextlib.contextmanager
    def place(self, case, need_mb):
        cfg = self.cfg
        problems = tclib.resource_problems(0, cfg['TC_WORK'], int(cfg['TC_DISK_LIMIT']))
        if problems:
            raise tclib.NotRun('; '.join(problems))
        idx, fd = self.pool.acquire(int(cfg['TC_PLACE_WAIT']))
        holder = None
        try:
            self.say(case, f'virtual-PC place {idx}')
            if need_mb and tclib.mem_available_mb() < need_mb and cfg['TC_MEMORY_HOLD'] == 'auto':
                holder = subprocess.Popen(
                    [sys.executable, os.path.join(HERE, 'tclib.py'), 'memhold', cfg['TC_BUILD_LOCK'],
                     cfg['TC_LOCK_DIR'], cfg['TC_PLACES']], start_new_session=True,
                    stdout=open(os.path.join(self.work, 'memhold.log'), 'a'), stderr=subprocess.STDOUT)
            if need_mb:
                got = tclib.wait_for(lambda: tclib.mem_available_mb() >= need_mb, int(cfg['TC_MEM_WAIT']), 3)
                if not got:
                    raise tclib.NotRun(f'memory: {tclib.mem_available_mb()} MB available, {need_mb} MB needed '
                                       f'after {cfg["TC_MEM_WAIT"]} s')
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
        try:
            if fn is None:
                raise tclib.NotRun('unknown case')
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
        except tclib.NotRun as exc:
            self.result(name, NOT_RUN, str(exc))
            status = NOT_RUN
        except Exception as exc:   # the harness itself: a person looks, it is not the product failing
            self.result(name, LOOK, f'harness error: {exc}')
            with open(os.path.join(self.work, f'{name}.trace'), 'w') as f:
                f.write(traceback.format_exc())
            status = 'error'
        secs = round(time.monotonic() - t0)
        self.timings.append((name, secs, status))
        self.say(name, f'took {secs} s')

    def run_cases(self, names, parallel=None):
        parallel = parallel or int(self.cfg['TC_PLACES'])
        self.box.up()
        t0 = time.monotonic()
        try:
            self.say('run', f'{self.version}: {", ".join(names)} ({parallel} at a time); work {self.work}')
            pc_cases = [n for n in names if CASES.get(n, (None, 0))[1] != 'external']
            ext_cases = [n for n in names if n not in pc_cases]
            with concurrent.futures.ThreadPoolExecutor(parallel) as ex:
                list(ex.map(self.run_case, pc_cases))
            for n in ext_cases:
                self.run_case(n)
        finally:
            self.box.down()
            if self.cfg.get('TC_KEEP_DISKS') != '1':
                subprocess.run(['rm', '-rf', os.path.join(self.work, 'disks')])
        self.release_unchanged()
        total = round(time.monotonic() - t0)
        self.say('run', 'times: ' + ', '.join(f'{n} {s} s' for n, s, _ in self.timings) + f'; total {total} s')
        return total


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

    def __getattr__(self, k):
        return getattr(self.pc, k)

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


def open_menu(p, one_line=0):
    """Before power-on: the firmware variables that open our menu (UEFI); BIOS: Space from SeaBIOS's start line."""
    if p.fw == 'uefi':
        p.set_fw_vars(tclib.menu_vars(one_line))
    p.start()
    if p.fw == 'bios':
        got = p.press_from_marker('spc', until=r'Image check|' + marker('menu_opens') + '|' + marker('kiosk'))
        p.say(f'Space from the firmware line: {got}')


MENU_LINE_KEYS = ('THIN', 'THIN_STICK', 'THIN_INSTALLED', 'CHECK', 'INSTALL_LINE', 'ERASE', 'UPDATE', 'RESET_HERE',
                  'RESET_INSTALLED', 'REMOVE_TC', 'MAKESTICK', 'WINDOWS')


def line_number(text, want, known):
    """The line number of want in our menu (a digit picks that line), from a screen reading: each copy of the reading
    (as shown, and two-level) after its "Started from" line; a read line counts only when it is near one of the known
    menu lines (OCR noise such as a stray "Kk)" is dropped)."""
    import difflib
    pieces = re.split(r'(?im)^\s*started from:.*$', text)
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
            return items.index(want) + 1
    return None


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
    test-signed list only). The production-keyed image must refuse the test key's list and start nothing: the key
    line, the stick's stop line, no test shell."""
    if not run.addon:
        raise tclib.NotRun('no test add-on in this version folder (built before build once)')
    p = _pc(run, case, 'uefi', 'stick', 'blank')
    p.addon = 'off'
    p.start()
    try:
        refused = p.wait(marker('refused_key'), 240)
        stop = refused and p.wait(marker('neither'), 120)
        time.sleep(20 * p.factor)   # a test shell would be up by now if anything had started
        shell = p.console.find(marker('shell'), p.mark)
        add = p.console.find(marker('addon'), p.mark)
        run.result(case, PASS if refused and stop and not shell and not add else FAIL,
                   f"add-on {p.addon_report or '?'}; console: "
                   f"{'refused the test-signed list' if refused else 'no refusal line in 240 s'}; "
                   f"{'stopped' if stop else 'no stop line'}; {'TEST SHELL STARTED' if shell else 'no test shell'}"
                   f"{'; ADD-ON LOADED' if add else ''}")
    finally:
        p.off()


def menu(run, case):
    """A start-up menu case: UEFI opened by firmware variables written while the PC is off (the loader's one line
    for 3 s, then our menu); BIOS by Space from SeaBIOS's start line. Console decides, the screen is checked."""
    name = case[len('menu-'):] if case.startswith('menu-') else case
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk, 'newstick' if extra == 'newstick' else '-')
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    open_menu(p, one_line=3)
    try:
        if fw == 'uefi':
            one = p.wait(re.escape(head), 120)
            run.result(f'{case} one line', PASS if one else FAIL,
                       head if one else f"console lacks '{head}' in 120 s")
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        how = 'firmware variables (no key)' if fw == 'uefi' else 'Space from the firmware line'
        detail = (f"console: {'our menu opened' if opened else 'our menu did not open in 180 s'} ({how}); "
                  f"screen: {'all lines as agreed' if screen_ok else '; '.join(r for r in report if r[:4] in ('MISS', 'SEEN')) or 'menu not read'} "
                  f"(shots/{case}-menu.png)")
        run.result(case, tclib.judge(bool(opened), screen_ok), detail)
    finally:
        p.off()


def q2_menu_uefi(run, case='q2-menu-uefi'):
    """Q2: the loader's one line, then our menu, UEFI, from the stick on a blank PC."""
    _menu_as(run, case, 'stick-blank')


def _menu_as(run, case, name):
    t = run.texts
    fw, boot, disk, extra, plus, minus = menu_case(name, t)
    p = _pc(run, case, fw, boot, disk)
    head = t['HEAD_STICK'] if boot == 'stick' else t['HEAD_DISK']
    open_menu(p, one_line=3)
    try:
        one = p.wait(re.escape(head), 120)
        opened = p.wait(marker('menu_opens'), 180)
        screen_ok, report = False, []
        if opened and p.wait_screen(head, 120, 'menu'):
            screen_ok, report = p.screen_check('menu', plus, minus, shoot=False)
        detail = (f"console: one line {'shown' if one else 'not seen'}, our menu {'opened' if opened else 'not opened'}"
                  f" (firmware variables, no key); screen: "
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


def early(run, case):
    """"Make a new stick" with a second (old) stick plugged in at power-on: offered and written."""
    fw = case.rsplit('-', 1)[1]
    boot = case.split('-')[1]
    p = _pc(run, case, fw, boot, 'blank' if boot == 'stick' else 'tc-new', 'oldstick')
    open_menu(p)
    try:
        if not p.wait(marker('menu_opens'), 180) or not p.wait_screen(run.texts['MAKESTICK'], 120, 'menu'):
            run.result(case, FAIL, f'our menu did not open (shots/{case}-menu.png)')
            return
        p.keys(*os.environ.get('MAKE_KEYS', 'end ret').split())
        if p.wait_screen(SCREEN['ms_look'][0], 120, 'start'):
            p.keys('ret')
        if not p.wait_screen(SCREEN['ms_found'][0], 180, 'found'):
            run.result(case, FAIL, f'stick not offered (shots/{case}-found.png)')
            return
        p.type(os.environ.get('MAKE_WORD', 'YES'))
        done = p.wait_screen(SCREEN['ms_done'][0], 1200, 'written')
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


def _pick(p, want, expect, label):
    """Pick a menu line by its number (read from the screen); check its screen came up, else again (3 times)."""
    for attempt in (1, 2, 3):
        n = line_number(p.read_screen(f'{label}-pick{attempt}'), want,
                        [p.run.texts[k] for k in MENU_LINE_KEYS] + ['Linux'])
        keys = [str(n), 'ret'] if n and n < 10 else ['end', 'up', 'ret']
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
        v = p.sh('cat /run/live/medium/version 2>/dev/null || cat /usr/lib/thinclient/version', 30).splitlines()
        got = v[-1].strip() if v else ''
        run.result(case, PASS if got == run.version else FAIL, f"installed version now '{got}'")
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


DESKWIN_SHELL = ('cat /proc/cmdline; echo "addon=$(cat /run/thinclient-test-addon 2>/dev/null)"; '
                 'echo "kvm=$([ -e /dev/kvm ] && echo yes || echo no)"; echo "mem_mb=$(free -m | awk \'/^Mem:/{print $2}\')"; '
                 'echo "cpus=$(nproc)"; '   # the mode as thinclient-host-mode.service decided it at this start
                 'echo "mode=$(cat /run/thinclient/host/mode.json 2>/dev/null | tr -d \'\\n\')"; '
                 'thinclient-host is-host && echo host=yes || echo host=no; thinclient-host report 2>&1 | head -30')


def desk_windows(run, case='desk-windows'):
    """Desks on a PC with Windows and the thin client (UEFI, Secure Boot, TPM, 8 GB, 4 processors, graphics with two
    outputs): install next to (stand-in) Windows, then start the installed thin client from the PC's own disk
    (systemd-boot; its entries and slots on TC_DATA, the XBOOTLDR partition, where the add-on is laid on too). Checks
    the start (the desktop route, systemd-boot, the add-on), then what the PC decides about desks (thinclient-host:
    host or native, and why). The desks themselves start only on a host."""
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
        out = p.sh(DESKWIN_SHELL, 120)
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
    facts = ' '.join(re.findall(r'^(kvm=\S+|mem_mb=\S+|cpus=\S+)', out, re.M))
    run.result(f'{case} desks', PASS if host else FAIL,
               f"{'host: desks run' if host else 'native, no desks'}"
               f"{': ' + why.group(1) if why else ''} ({facts})")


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
    """A real erase from the stick on a used UEFI disk, then the same PC from its own disk: the loader's one line
    reads "Started from: this PC (installed thin client)" at that first start."""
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
    p.set_fw_vars({'LoaderConfigTimeoutOneShot': '3'})   # the one line only; our menu stays closed
    p.pc.boot = 'disk'
    p.start()
    try:
        head = run.texts['HEAD_DISK']
        one = p.wait(r'Started from: ', 180)
        run.result(case, PASS if one and head in one else FAIL, f"first start shows: {(one or 'nothing').strip()}")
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


GRUBENVS = {'grub-nokey': 'slot=A', 'grub-space': 'slot=A', 'grub-enter': 'slot=A menu_wait=30',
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
        elif case in ('grub-space', 'grub-enter'):
            if case == 'grub-space':
                p.say(f"Space from the firmware line: {p.press_from_marker('spc', until=marker('menu_opens'))}")
            else:
                p.wait_screen('Started from', 90, 'grub')
                p.keys('ret')
            opened = p.wait(marker('menu_opens'), 240)
            ok = bool(opened) and p.wait_screen(t['HEAD_DISK'], 120, 'menu') and \
                p.screen_check('menu', [t['HEAD_DISK'], t['THIN'], 'Windows', t['RESET_HERE'], t['MAKESTICK']],
                               [t['HEAD_STICK'], t['ERASE']], shoot=False)[0]
            run.result(case, tclib.judge(bool(opened), ok), f'shots/{case}-menu.png')
        else:   # grub-other: GRUB's highlighted (default) line must be Windows
            hl = ''
            for i in range(1, 30):
                txt = tclib.one_line(p.read_screen(f'grub{i}'))
                if re.search(r'Windows|Thin|Started', txt):
                    hl = txt
                    break
                time.sleep(1)
            run.result(case, PASS if 'Windows' in hl else FAIL, f"highlighted: '{hl[:120]}'")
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
def _external(run, case, key, lock_build=False, need_mb=0, wait_s=3600):
    """A case run by a command from the settings (private: it needs the test company, tunnels or a Windows PC).
    Exit 0 PASS, 4 not run, anything else FAIL; it may add its own lines to the results file."""
    cmd = run.cfg.get(key, '')
    if not cmd:
        raise tclib.NotRun(f'{key} is not set')
    problems = tclib.resource_problems(0, run.cfg['TC_WORK'], int(run.cfg['TC_DISK_LIMIT']))
    if problems:
        raise tclib.NotRun('; '.join(problems))
    env = dict(os.environ, TC_VERSION_DIR=run.version_dir, TC_VERSION=run.version, TC_RESULTS_FILE=run.results,
               TC_RUN_WORK=run.work)
    lockfd = None
    try:
        if lock_build:
            run.say(case, 'waiting for the build lock')
            got = tclib.wait_for(lambda: tclib.try_lock(run.cfg['TC_BUILD_LOCK']), wait_s, 10)
            if not got:
                raise tclib.NotRun(f'the build lock was not free in {wait_s} s')
            lockfd = got
            if need_mb and not tclib.wait_for(lambda: tclib.mem_available_mb() >= need_mb, wait_s, 30):
                raise tclib.NotRun(f'memory: {tclib.mem_available_mb()} MB available, {need_mb} MB needed')
        logf = os.path.join(run.work, f'{case}.log')
        with open(logf, 'w') as f:
            rc = subprocess.run(['bash', '-c', cmd], env=env, stdout=f, stderr=subprocess.STDOUT).returncode
        if rc == 4:
            raise tclib.NotRun(f'{key} says it cannot run (log {logf})')
        run.result(case, PASS if rc == 0 else FAIL, f'exit {rc}; log {logf}')
    finally:
        if lockfd is not None:
            os.close(lockfd)


def desk(run):
    """The desk cases: the private case script (TC_DESKCASE) in a chroot of the image (KVM). Under the build lock,
    as in December 2026 (its PCs take the build VM's grown memory)."""
    script = run.cfg.get('TC_DESKCASE', '')
    if not script or not os.path.isfile(script):
        raise tclib.NotRun('TC_DESKCASE is not set or missing')
    run.cfg.setdefault('TC_DESK_CMD', f'bash {os.path.join(HERE, "tc-round.sh")} desk-chroot')
    os.environ['TC_DESKCASE'] = script
    _external(run, 'desk-cases', 'TC_DESK_CMD', lock_build=True)


def hpc(run):
    """P295's multi-desk PC (8 GB): the configured command, under the build lock (the memory grows under it)."""
    _external(run, 'hpc', 'TC_HPC_CMD', lock_build=True, need_mb=int(run.cfg['TC_BIG_PC_MEMORY_MB']),
              wait_s=int(run.cfg['TC_BIG_PC_WAIT']))


def windows(run):
    """The Windows 11 PC with BitLocker (install, BitLocker, remove): the configured command, under the build lock."""
    _external(run, 'windows', 'TC_WINDOWS_CMD', lock_build=True)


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
    **{f'menu-{c}': (menu, NEED) for c in MENU_CASES},
    **{c: (early, NEED) for c in ('early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios')},
    'journal-disk': (journal, NEED),
    'journal-stick': (journal, NEED),
    'update': (update, NEED),
    'install-full': (installfull, NEED),
    'bios-install-title': (biosinstall, NEED),
    'erase-uefi-heading': (eraseheading, NEED),
    'erase-abort': (eraseabort, NEED),
    'install-texts': (install_texts, NEED),
    'erase-bios': (erase_bios, NEED),
    **{c: (grub, NEED) for c in GRUBENVS},
    **{c: (owndev, NEED) for c in ('own-uefi-stick', 'own-uefi-disk', 'own-bios-stick')},
    'desk-windows': (desk_windows, 'big'),
    'desk-cases': (desk, 'external'),
    'hpc': (hpc, 'external'),
    'windows': (windows, 'external'),
}
# The names the tier table uses (tiers.json "cases"), as groups of the cases above.
GROUPS = {
    'quick': ['q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk'],
    'menu': [f'menu-{c}' for c in MENU_CASES] + ['nokey-stick', 'nokey-disk'],
    'early': ['early-stick-uefi', 'early-stick-bios', 'early-disk-uefi', 'early-disk-bios'],
    'journal': ['journal-disk', 'journal-stick'],
    'update': ['update'],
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
}
FULL_ORDER = ['menu', 'early', 'journal', 'update', 'installfull', 'biosinstall', 'eraseheading', 'eraseabort',
              'texts', 'grub', 'owndev', 'addonoff', 'desk', 'deskwin', 'hpc', 'windows']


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
        names += [c for c in d['cases'] if c not in ('q1-stick-start', 'q2-menu-uefi', 'q3-nokey-disk', 'full')]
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
            CASES[k] = (fn, NEED)
    run = Run(cfg, a.version_dir)
    if a.cmd == 'quick':
        names = quick_cases(a.base, a.head, [c for c in a.cases.split(',') if c])
    elif a.cmd == 'full':
        skip = set(expand([c for c in a.skip.split(',') if c]))
        names = [c for c in expand(FULL_ORDER) if c not in skip]
    else:
        names = expand(a.cases)
    run.run_cases(names)
    with open(run.results, encoding='utf-8') as fh:
        counts = tclib.summarise(fh)
    print(f'results {run.results}: ' + ', '.join(f'{k} {v}' for k, v in counts.items()), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
