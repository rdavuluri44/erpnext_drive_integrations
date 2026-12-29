#!/usr/bin/env python3
"""Virtual PCs for the thin-client test harness (P303): QEMU with OVMF (Secure Boot, Microsoft's keys) or SeaBIOS,
a software TPM, the stick on USB and the PC's own disk on NVMe, run inside the harness's tools container.

Two halves:
  - on the build machine (as root): Box (the container) and PC (one virtual PC): its monitor socket, its serial
    console (tclib.Console), its test shell, screenshots and screen reading. Every wait has a deadline and a marker.
  - inside the container: `python3 /t/tcpc.py inner OP ...` (start, alive, kill, vars, ocr), called through Box.

A PC's disks and firmware file are read or changed only while it is off (its QEMU process gone): PC.off() waits for
that, and the methods that read disks or set firmware variables refuse otherwise (design 4.3, fixes 1 and 4).

The test add-on (P303 "build once", ../test_addon.py): the version under test is the production-keyed release image;
its test stick carries the add-on (tc-test-addon.img in the version folder). Before EVERY power-on, inside the
container, the add-on is laid on again on each of the PC's disks that hold thin-client boot lines (the stick, the PC's
own disk, a second stick), because the thin client rewrites its boot lines (its own menu, an update, a new boot set).
A qcow2 disk is reached as a raw file through qemu-storage-daemon's FUSE export. The office desktop that starts
through GRUB (TC_DATA, EFI/debian/grub.cfg) gets the add-on next to its slots and on its initrd lines. A case can ask
for the release state instead (addon 'off': the add-on taken off every disk before the power-on).
Written with AI assistance (Claude Code).
"""
import contextlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tclib  # noqa: E402

OVMF_CODE = '/usr/share/OVMF/OVMF_CODE_4M.secboot.fd'
OVMF_VARS = '/usr/share/OVMF/OVMF_VARS_4M.ms.fd'   # Microsoft's keys enrolled, as a PC ships
SHELL_MARK = 'Started singletest-shell'             # the test shell (the test add-on's unit) is up
ADDON_FILE = 'tc-test-addon.img'                    # in the version folder (test_addon.ADDON_NAME; a test checks)
NOLIST_STICK = 'stick-nolist.img'   # tc-round.sh build: the same release files on a stick with no signed list, no
#                                     release mark and no add-on (the release image starts it "unverified")
DESKTOP_ADDON = '/tc-test-addon.img'                # on an office desktop's TC_DATA, next to its slots
DESKTOP_INITRD = re.compile(r'initrd (/\$tc\w+/initrd\.img)(?! /tc-test-addon\.img)')
# The "hp" profile (28 December 2026: a stick that hung at its start screen on a laptop with Windows beside it, while
# every virtual PC of the rounds started): a virtual PC shaped like such a laptop, as far as QEMU goes.
#   - no serial port at ttyS0 (the laptop has none; a stick's line names console=ttyS0, so /dev/console is a port
#     with no chip behind it); the test shell stays on ttyS1 (COM2) when the add-on is laid on;
#   - the hardware clock in local time, as Windows keeps it (India, +05:30; a POSIX zone, so no zone files needed);
#   - the panel's size (1920x1080) on the standard VGA card, with EDID; Secure Boot, a TPM 2.0, a PS/2 keyboard (QEMU's
#     q35 default), the stick on USB and a disk with Windows' partitions (tcdisk.sh "win") as every UEFI case has.
# Read from the screen only: a case on this profile has no serial log to wait on.
# What QEMU cannot be: Intel graphics (i915 taking over from the firmware's screen during the start-up image), the
# laptop's own firmware and TPM, its I2C touchpad, its Wi-Fi, a real USB stick's speed.
PROFILES = ('', 'hp')
HP_TZ = 'IST-5:30'
HP_PANEL = (1920, 1080)


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


# ---------------------------------------------------------------------------------------------------- host side
class Box:
    """The tools container of one run: the run's work folder as /w, this folder as /t, the version as /new."""

    def __init__(self, name, image, work, version_dir, old_dir='', old_p296_dir=''):
        self.name, self.image, self.work = name, image, work
        # /m: the module from the harness's own checkout (test_addon.py: the add-on's code, one source)
        self.mounts = [(work, '/w', 'rw'), (HERE, '/t', 'ro'), (os.path.dirname(HERE), '/m', 'ro'),
                       (version_dir, '/new', 'ro')]
        if old_dir:
            self.mounts.append((old_dir, '/old', 'ro'))
        if old_p296_dir:
            self.mounts.append((old_p296_dir, '/oldp296', 'ro'))

    def up(self):
        for sub in ('disks', 'run', 'logs', 'shots'):
            os.makedirs(os.path.join(self.work, sub), exist_ok=True)
        subprocess.run(['docker', 'rm', '-f', self.name], capture_output=True)
        args = ['docker', 'run', '-d', '--init', '--name', self.name, '--privileged', '--device', '/dev/kvm',
                '--network', 'none']
        for src, dst, mode in self.mounts:
            args += ['-v', f'{src}:{dst}:{mode}']
        subprocess.run(args + [self.image, 'sleep', 'infinity'], check=True, capture_output=True)

    def down(self):
        subprocess.run(['docker', 'rm', '-f', self.name], capture_output=True)

    def run(self, args, timeout=600, check=True, env=None):
        cmd = ['docker', 'exec', '-i']
        for k, v in (env or {}).items():
            cmd += ['-e', f'{k}={v}']
        p = subprocess.run(cmd + [self.name] + args, capture_output=True, text=True, timeout=timeout)
        if check and p.returncode != 0:
            raise RuntimeError(f'{" ".join(args[:4])}: exit {p.returncode}: {(p.stderr or p.stdout).strip()[-400:]}')
        return p

    def inner(self, *args, timeout=600, check=True):
        return self.run(['python3', '/t/tcpc.py', 'inner'] + [str(a) for a in args], timeout, check)

    def disk(self, name, kind, grubenv=None, timeout=900):
        p = self.run(['bash', '/t/tcdisk.sh', name, kind], timeout, check=False,
                     env={'GRUBENV': grubenv} if grubenv else None)
        if p.returncode == 4:   # a setting or older version is missing: a FAIL naming it (P306), not "not run"
            raise tclib.Missing(p.stdout.strip().replace('MISSING: ', ''))
        if p.returncode != 0:
            raise RuntimeError(f'disk {name} ({kind}): {(p.stderr or p.stdout).strip()[-400:]}')
        return p.stdout


GONE = object()   # wait_screen_any's check: the PC turned itself off
END_EVENT_WAIT = 2.0   # s: QEMU's end (its SHUTDOWN event written, its process gone) is read again for this long


class PC:
    def __init__(self, box, name, fw='uefi', boot='stick', disk='-', extra='-', memory_mb=2048, cpus=2):
        assert fw in ('uefi', 'bios') and boot in ('stick', 'disk')
        self.box, self.name, self.fw, self.boot, self.disk, self.extra = box, name, fw, boot, disk, extra
        self.memory_mb, self.cpus = memory_mb, cpus
        self.work = box.work
        self.console = tclib.Console(os.path.join(self.work, 'logs', f'{name}-none.log'))
        self.biosdbg = None
        self.mark = 0
        self.started = False
        self.gone = False   # the virtual PC turned itself off while a screen was read (its monitor socket is gone)
        self.last_screen = ''   # the last reading of its screen
        self.started_at = time.time()
        self.factor = 1.0   # TC_DEADLINE_FACTOR: every deadline stretched on a loaded machine
        self.addon = 'on'   # 'on': the test add-on laid on before every power-on; 'off': taken off (release state);
        # 'keep': the boot lines left as the stick has them (the add-on laid on once, then kept only as long as the
        # thin client keeps it: a person's stick between its starts)
        self.stick_file = ''   # another stick of the version folder, e.g. NOLIST_STICK
        self.heads = 1      # monitors the graphics can drive (2: virtio-vga with two outputs, as a desks PC needs)
        self.profile = ''   # '' the rounds' usual virtual PC; 'hp': shaped like a laptop with Windows beside it
        self.addon_file = ''   # another add-on file of the version folder (e.g. one built --no-software-render)
        self.addon_report = ''
        self.note = log     # where the add-on's line goes (tccases: the case's own log)

    # paths on the build machine
    def path(self, *parts):
        return os.path.join(self.work, *parts)

    # ---------------------------------------------------------------- power
    def start(self):
        if self.started and self.alive():
            raise RuntimeError(f'{self.name} is already on')
        stamp = time.strftime('%m%dT%H%M%S', time.gmtime())
        p = self.box.inner('start', json.dumps({'run': self.name, 'fw': self.fw, 'boot': self.boot, 'disk': self.disk,
                                                'extra': self.extra, 'mem': self.memory_mb, 'cpus': self.cpus,
                                                'stamp': stamp, 'addon': self.addon, 'heads': self.heads,
                                                'profile': self.profile, 'addon_file': self.addon_file,
                                                'stick_file': self.stick_file}),
                           timeout=300)
        self.addon_report = '; '.join(line for line in p.stdout.splitlines() if line.startswith('test add-on'))
        if self.addon_report:
            self.note(self.addon_report)
        self.console = tclib.Console(self.path('logs', f'{self.name}-{stamp}.log'))
        self.biosdbg = tclib.Console(self.path('logs', f'{self.name}-{stamp}.bios.log')) if self.fw == 'bios' else None
        self.mark = 0
        self.started = True
        self.gone = False
        self.started_at = time.time()
        if self.fw == 'uefi' and self.profile != 'hp':   # the hp profile has no serial log to read this from
            # under load OVMF can miss the USB stick ("No bootable option"): reset, twice at most
            for attempt in (1, 2):
                got = self.console.wait(r'BdsDxe: starting|No bootable option', 60, since=self.mark)
                if not got or 'No bootable option' not in got:
                    break
                log(f'   {self.name}: the firmware found nothing to start: reset {attempt}')
                self.mark = self.console.mark()
                self.hmp('system_reset')
        return p.stdout.strip()

    def alive(self):
        return self.box.inner('alive', self.name, check=False).returncode == 0

    def power_key(self, deadline=120):
        """The power key, as a person turns the PC off (ACPI); True when the PC turned itself off within deadline.
        Then, or when it did not, QEMU is stopped as off() does."""
        with contextlib.suppress(OSError, RuntimeError):
            self.hmp('system_powerdown')
        gone = tclib.wait_for(lambda: not self.alive(), deadline * self.factor, every=1.0) is True
        self.off()
        return gone

    def off(self, deadline=60):
        """Quit QEMU and wait until its process is gone (only then are its disks and firmware file read)."""
        if self.started:
            try:
                self.hmp('quit')
            except OSError:
                pass
        if tclib.wait_for(lambda: not self.alive(), deadline, every=0.5) is not True:
            self.box.inner('kill', self.name, check=False)
            if tclib.wait_for(lambda: not self.alive(), 20, every=0.5) is not True:
                raise RuntimeError(f'{self.name}: QEMU did not stop')
        self.box.inner('tpmstop', self.name, check=False)
        self.started = False

    def require_off(self, what):
        if self.alive():
            raise RuntimeError(f'{self.name}: {what} only while the PC is off')

    # ---------------------------------------------------------------- firmware variables (PC off)
    def set_fw_vars(self, values):
        if self.fw != 'uefi':
            raise ValueError('firmware variables are for UEFI PCs')
        self.require_off('firmware variables are written')
        return self.box.inner('vars', self.name, 'set', json.dumps(values)).stdout.strip()

    def del_fw_vars(self, names=tclib.MENU_VARS_OFF):
        self.require_off('firmware variables are deleted')
        return self.box.inner('vars', self.name, 'delete', *names).stdout.strip()

    def boot_lines(self):
        """The stick's systemd-boot entries and GRUB menus as they are on it now, its partitions' own IDs, and the
        entries' dates (PC off; the stick's copy is made first when the PC has not started yet): {'entries': {name:
        text}, 'grub': {path: text}, 'part_ids': [...], 'dates': [...]}."""
        self.require_off('its stick is read')
        return json.loads(self.box.inner('bootlines', self.name, self.stick_file or '').stdout)

    def labels(self, disk=None):
        self.require_off('its disks are read')
        return self.box.run(['bash', '/t/tcdisk.sh', 'labels', disk or self.disk]).stdout.split()

    # ---------------------------------------------------------------- monitor, keys, screen
    def hmp(self, command, timeout=10):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        s.connect(self.path('run', f'{self.name}.mon'))
        try:
            buf = b''
            end = time.monotonic() + timeout
            while b'(qemu)' not in buf and time.monotonic() < end:
                buf += s.recv(65536)
            s.sendall(command.encode() + b'\n')
            buf = b''
            if command == 'quit':
                return ''
            while buf.count(b'(qemu)') < 1 and time.monotonic() < end:
                try:
                    chunk = s.recv(65536)
                except socket.timeout:
                    break
                if not chunk:
                    break
                buf += chunk
            return tclib.ANSI.sub(b'', buf).decode(errors='replace').replace('(qemu)', '').strip()
        finally:
            s.close()

    def keys(self, *keys, gap=0.4):
        for k in keys:
            self.hmp(f'sendkey {k}')
            time.sleep(gap)

    def qmp(self, commands, timeout=10):
        """QMP commands in one connection (the greeting and qmp_capabilities first); returns their answers."""
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        s.connect(self.path('run', f'{self.name}.qmp'))
        buf = b''

        def answer():
            nonlocal buf
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    with contextlib.suppress(ValueError):
                        msg = json.loads(line)
                        if 'return' in msg or 'error' in msg or 'QMP' in msg:
                            return msg
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
            raise RuntimeError(f'{self.name}: no QMP answer in {timeout} s')
        try:
            answer()                                    # the greeting
            out = []
            for cmd in [{'execute': 'qmp_capabilities'}] + list(commands):
                s.sendall(json.dumps(cmd).encode() + b'\n')
                out.append(answer())
            return out[1:]
        finally:
            s.close()

    def key_events(self, steps, gap=0.15):
        """Keys pressed and let go one by one (QEMU's key names, the qcodes: ctrl, alt, shift, tab, grave_accent,
        spc, up, down, left, right, ret, esc, f, equal, minus, 0, p ...). steps: "down:ctrl", "up:ctrl",
        "tap:tab" (down and up), "sleep:0.8" (seconds)."""
        for step in steps:
            what, _, arg = step.partition(':')
            if what == 'sleep':
                time.sleep(float(arg))
                continue
            downs = {'down': [True], 'up': [False], 'tap': [True, False]}[what]
            self.qmp([{'execute': 'input-send-event', 'arguments': {'events': [
                {'type': 'key', 'data': {'down': d, 'key': {'type': 'qcode', 'data': arg}}}]}} for d in downs])
            time.sleep(gap)

    def click_at(self, xf, yf):
        """A left click at a place of the screen, as fractions of its width and height (the USB tablet)."""
        pos = [{'type': 'abs', 'data': {'axis': 'x', 'value': int(max(0.0, min(1.0, xf)) * 32767)}},
               {'type': 'abs', 'data': {'axis': 'y', 'value': int(max(0.0, min(1.0, yf)) * 32767)}}]
        btn = [{'type': 'btn', 'data': {'down': d, 'button': 'left'}} for d in (True, False)]
        self.qmp([{'execute': 'input-send-event', 'arguments': {'events': pos}},
                  {'execute': 'input-send-event', 'arguments': {'events': btn[:1]}},
                  {'execute': 'input-send-event', 'arguments': {'events': btn[1:]}}])

    def type(self, text, enter=True):
        for c in text:
            k = f'shift-{c.lower()}' if c.isupper() else ('spc' if c == ' ' else c)
            self.hmp(f'sendkey {k}')
            time.sleep(0.15)
        if enter:
            self.hmp('sendkey ret')

    def shot(self, label, head=None):
        """The screen as a PNG; head: another output of a two-output graphics card (1: the second monitor)."""
        png = self.shot_path(label)
        with __import__('contextlib').suppress(FileNotFoundError):
            os.unlink(png)
        where = f' video0 {head}' if head is not None else ''
        try:
            self.hmp(f'screendump /w/shots/{self.name}-{label}.png -f png{where}')
        except OSError:
            # 29 December 2026 (NEG1): the PC turned itself off (the image check's refusal ends in a power-off), so
            # its monitor socket is gone. Before, that stopped the case as a harness error ("No such file"); now
            # there is no picture and a screen wait ends (wait_screen_any), so the case reports what it saw. Only
            # when QEMU is really gone (review, 29 December 2026): any other error (a timeout on a loaded machine)
            # is raised, and why it ended is QEMU's own SHUTDOWN event (switched_off), not the missing socket.
            # the monitor socket can go a moment before the process: wait up to END_EVENT_WAIT s for QEMU to be gone
            if tclib.wait_for(lambda: not self.alive(), END_EVENT_WAIT, every=0.2) is not True:
                raise
            if not self.gone:
                self.gone = True
                self.note(f'   {self.name}: no screenshot {label}: '
                          + ('the PC switched itself off' if self.switched_off()
                             else f'the PC ended without switching off ({self.end_reason() or "no SHUTDOWN event"})'))
            return png
        # 30 s (was 10): on a loaded machine (two runners and the Windows PC) QEMU wrote a dump after 10 s, and the
        # reading then stopped the case with "No such file" (round 20261221-1354dea, erase-uefi-heading)
        if not tclib.wait_for(lambda: os.path.exists(png) and os.path.getsize(png) > 0, 30 * self.factor, every=0.2):
            self.note(f'   {self.name}: no screenshot {label} in {30 * self.factor:.0f} s')
        return png

    def read_screen(self, label, shoot=True):
        if shoot and not os.path.exists(self.shot(label)):
            return ''   # no picture: read as an empty screen, so a waiting loop tries again
        text = self.box.inner('ocr', self.name, label, timeout=120).stdout
        self.last_screen = text
        return text

    def screen_check(self, label, plus=(), minus=(), shoot=True):
        """A check of one picture: without a picture it fails (review, 29 December 2026: a check with only texts that
        must not show passed on an empty reading)."""
        text = self.read_screen(label, shoot)
        if not os.path.exists(self.shot_path(label)):
            return False, f'no picture {label}' + (' (the PC is off)' if self.gone else '')
        ok, report = tclib.ocr_match(text, plus, minus)
        return ok, report

    def shot_path(self, label):
        return self.path('shots', f'{self.name}-{label}.png')

    def end_reason(self):
        """Why QEMU ended, from its own SHUTDOWN event on the event socket (inner qmplog): 'guest-shutdown' (the PC
        switched itself off: ACPI, or the image check's power-off), 'host-qmp-quit' (the harness quit it), ...;
        None when no such event was written (QEMU crashed or was killed, or the container ended). The logger may write
        the event a moment after QEMU ends: read again for up to END_EVENT_WAIT s before saying there is none."""
        return tclib.wait_for(self._shutdown_reason, END_EVENT_WAIT, every=0.2) or None

    def _shutdown_reason(self):
        reason = None
        with contextlib.suppress(OSError):
            with open(self.path('run', f'{self.name}.events'), encoding='utf-8') as handle:
                for line in handle:
                    with contextlib.suppress(ValueError):
                        msg = json.loads(line)
                        if msg.get('event') == 'SHUTDOWN':
                            data = msg.get('data') or {}
                            reason = data.get('reason') or ('guest' if data.get('guest') else 'host')
        return reason

    def switched_off(self):
        """True when the PC switched itself off (QEMU's SHUTDOWN event, reason guest-shutdown) and QEMU is gone."""
        return self.end_reason() == 'guest-shutdown' and not self.alive()

    def wait_screen(self, text, deadline, label, every=3.0):
        """Screenshots until the reading shows text; True or False at the deadline."""
        def check():
            seen = self.read_screen(label)
            return GONE if self.gone else tclib.ocr_match(seen, [text])[0]
        got = tclib.wait_for(check, deadline * self.factor, every)
        return bool(got) and got is not GONE

    def wait_screen_any(self, texts, deadline, label, every=3.0):
        """Screenshots until the reading shows one of texts (checked in the order given: put a screen whose text
        holds another's first, e.g. "No new USB stick found" before "Found"); that text, or None at the deadline. A
        case that waits for one screen ends as soon as a final screen that rules it out is shown (P306)."""
        def check():
            seen = self.read_screen(label)
            if self.gone:
                return GONE   # the PC turned itself off: none of the texts can come any more
            return next((t for t in texts if tclib.ocr_match(seen, [t])[0]), None)
        got = tclib.wait_for(check, deadline * self.factor, every)
        return None if got is GONE else got or None

    # ---------------------------------------------------------------- console and the test shell
    def wait(self, pattern, deadline, count=1, since=None, fail=r'Kernel panic|end Kernel panic'):
        got = self.console.wait(pattern, deadline * self.factor, self.mark if since is None else since, count, fail,
                                gone=(lambda: not self.alive()) if self.started else None)
        if isinstance(got, tuple) and got[0] == 'gone':
            # a harness error ("needs a look"), not the product failing: the virtual PC is not there any more
            kills = tclib.host_oom_kills(self.started_at - 60)
            why = (f'the host ran out of memory and killed {", ".join(kills)}' if kills
                   else 'no out-of-memory kill in the host log')
            raise RuntimeError(f'{self.name}: the virtual PC stopped by itself (QEMU gone; {why}); last console line: '
                               f'{got[1][:160]!r}')
        if isinstance(got, tuple):
            raise RuntimeError(f'{self.name}: {got[1].strip()[:200]}')
        return got

    def remark(self):
        self.mark = self.console.mark()
        return self.mark

    def press_from_marker(self, key='spc', until=r'Image check|Started thinclient-install|Started thinclient-kiosk', window=20.0):
        """For the cases about a key itself: press it every 0.1 s from the firmware's own start line (UEFI: OVMF's
        "BdsDxe: starting"; BIOS: SeaBIOS's "Booting from" on its debug port) until the console shows until, or the
        window ends. Returns seconds pressed and whether until was seen."""
        if self.fw == 'uefi':
            seen = self.console.wait(r'BdsDxe: starting', 60, since=self.mark)
        else:
            seen = self.biosdbg.wait(r'Booting from', 60) if self.biosdbg else None
        t0 = time.monotonic()
        stop = False
        while time.monotonic() - t0 < window:
            self.hmp(f'sendkey {key}')
            time.sleep(0.1)
            if self.console.find(until, since=self.mark):
                stop = True
                break
        return {'marker': bool(seen), 'pressed_s': round(time.monotonic() - t0, 1), 'until_seen': stop}

    def sh(self, command, timeout=120):
        """A command on the test shell (second serial port), only once Linux started it since the last firmware
        start (typed into a boot menu, it would pick menu lines)."""
        if not self.console.shell_ready(SHELL_MARK.encode()):
            raise RuntimeError('the test shell has not started since the last power-on or restart')
        s = socket.socket(socket.AF_UNIX)
        s.connect(self.path('run', f'{self.name}.sh'))
        s.settimeout(1)

        def drain():
            out = b''
            try:
                while True:
                    chunk = s.recv(65536)
                    if not chunk:
                        return out
                    out += chunk
            except socket.timeout:
                return out
        try:
            drain()
            # PS2 empty too: a command spanning lines (a quoted JavaScript expression of the browser case) made bash
            # print its "> " prompt once per line before the answer, on the answer's own line (round 20261224-83990ca:
            # "no-answer" with the whole answer behind the prompts)
            s.sendall(b'stty -echo 2>/dev/null; export PS1= PS2= TERM=dumb; bind "set enable-bracketed-paste off" '
                      b'2>/dev/null\n')
            time.sleep(0.5)
            drain()
            mark = uuid.uuid4().hex[:8]
            # the end mark is printed by printf from two halves, so the command's own echo never holds it: a shell
            # that had not yet taken "stty -echo" (own-bios-stick, 20 December 2026: the command used right as the
            # shell started) echoed the command, and the mark inside that echo cut the answer to the echo alone
            s.sendall(f"{command}; printf '\\n__%s%s__ %s\\n' {mark[:4]} {mark[4:]} \"$?\"\n".encode())
            out, end = b'', time.monotonic() + timeout
            pat = f'__{mark}__ '.encode()
            while time.monotonic() < end and pat not in out:
                out += drain()
            text = out.split(pat)[0] if pat in out else out
            text = tclib.ANSI.sub(b'', text).decode(errors='replace').replace('\r', '')
            # an echoed command line (echo still on) is not part of the answer
            lines = [line for line in text.split('\n') if "printf '\\n__%s%s__ %s" not in line]
            return '\n'.join(lines).strip()
        finally:
            s.close()


# ---------------------------------------------------------------------------------------------------- inside
def _pid(run):
    try:
        return int(open(f'/w/run/{run}.pid').read().strip())
    except (OSError, ValueError):
        return None


def _alive(run):
    pid = _pid(run)
    if not pid:
        return False
    try:
        return run.encode() in open(f'/proc/{pid}/cmdline', 'rb').read()
    except OSError:
        return False


@contextlib.contextmanager
def raw_view(path):
    """A disk as a raw file: a raw image as it is; a qcow2 disk through qemu-storage-daemon's FUSE export (writes go
    into that qcow2, never into its backing image). Only while no QEMU uses the disk."""
    if not path.endswith('.qcow2'):
        yield path
        return
    base = os.path.basename(path)[:-len('.qcow2')]
    view, pidf = f'/w/run/view-{base}.raw', f'/w/run/view-{base}.pid'
    with open(view, 'w'):
        pass
    subprocess.run(['qemu-storage-daemon', '--blockdev', f'driver=file,node-name=f,filename={path}',
                    '--blockdev', 'driver=qcow2,node-name=q,file=f',
                    '--export', f'type=fuse,id=e,node-name=q,mountpoint={view},writable=on',
                    '--pidfile', pidf, '--daemonize'], check=True, capture_output=True)
    try:
        yield view
    finally:
        try:
            pid = int(open(pidf).read().strip())
            os.kill(pid, 15)
            for _ in range(400):   # gone within 20 s: the export is unmounted and the qcow2 closed
                os.kill(pid, 0)
                time.sleep(0.05)
        except (OSError, ValueError):
            pass
        for f in (view, pidf):
            with contextlib.suppress(OSError):
                os.unlink(f)


def desktop_with_addon(text):
    """The office desktop's GRUB menu (tc_route=desktop) with the add-on as a second initrd on each slot line."""
    return DESKTOP_INITRD.sub(lambda m: f'initrd {m.group(1)} {DESKTOP_ADDON}', text)


def desktop_without_addon(text):
    return text.replace(f'/initrd.img {DESKTOP_ADDON}', '/initrd.img')


def _part(ta, raw, offset):
    """test_addon's mtools access to any FAT partition of a disk (by byte offset)."""
    p = ta.Esp.__new__(ta.Esp)
    p.image, p.run = f'{raw}@@{offset}', subprocess.run
    return p


def addon_disk(path, mode, addon, ta=None, serial=True):
    """The add-on on (mode 'on') or off one disk; returns a short report. A disk without thin-client boot lines (a
    blank or Windows disk, an old stick not yet written) is left alone. serial=False: the boot lines keep the release's
    own options (no serial console; the hp profile, read from the screen only)."""
    if ta is None:
        sys.path.insert(0, '/m')
        import test_addon as ta
    with raw_view(path) as raw:
        try:
            parts = ta.gpt_partitions(raw)
        except (OSError, ValueError):
            return 'no GPT, left alone'
        if 'TC_EFI' in parts:
            esp = ta.Esp(raw)
            if not ta._entries(esp) and all(esp.read(m) is None for m in ta.GRUB_MENUS):
                return 'no boot lines, left alone'
            if mode == 'on':
                ta.apply(raw, addon, serial=serial)
            else:
                ta.remove(raw)
            on, lines = ta.status(raw)
            if mode == 'on':
                return f'on ({lines} boot lines load it)'
            return 'off' if not on and not lines else f'STILL ON ({lines} lines)'
        if 'TC_DATA' not in parts:
            return 'no boot lines, left alone'
        # the thin client next to another system (an office desktop): TC_DATA holds the slots
        data = _part(ta, raw, parts['TC_DATA'][0])
        said = []
        n = xbootldr_addon(ta, data, mode, addon, serial)
        if n is not None:   # systemd-boot: our entries on TC_DATA (its XBOOTLDR partition)
            said.append(f'{n} systemd-boot lines on TC_DATA')
        esp_name = next((n for n in parts if n.lower().startswith('efi system')), None)
        esp = _part(ta, raw, parts[esp_name][0]) if esp_name else None
        cfg = (esp.read('EFI/debian/grub.cfg') or b'').decode() if esp else ''
        if 'tc_route=desktop' in cfg:   # GRUB (before P223, or kept): its menu on the EFI partition
            if mode == 'on':
                data.write(DESKTOP_ADDON.lstrip('/'), addon)
                new = desktop_with_addon(cfg)
                new = ta.grub_with_serial(new) if serial else ta.grub_without_serial(new)   # as on a stick
            else:
                data.delete(DESKTOP_ADDON.lstrip('/'))
                new = ta.grub_without_serial(desktop_without_addon(cfg))
            if new != cfg:
                esp.write('EFI/debian/grub.cfg', new.encode())
            said.append(f'{new.count("/initrd.img " + DESKTOP_ADDON)} GRUB lines')
        if not said:
            return 'no boot lines, left alone'
        return f'{mode} (next to another system: {", ".join(said)} load it)' if mode == 'on' else \
            f'off (next to another system: {", ".join(said)} still load it)'


def xbootldr_addon(ta, part, mode, addon, serial=True):
    """The add-on on one FAT partition that holds our systemd-boot entries (an office desktop's TC_DATA, systemd-boot's
    XBOOTLDR partition: an entry's paths are on its own partition). Lines that load it afterwards, or None when the
    partition holds none of our entries. The entry edit is test_addon's own (sd_with_addon, sd_without_addon)."""
    names = [n for n in ta._entries(part)]
    ours = {}
    for n in names:
        text = (part.read(f'{ta.SD_ENTRIES}/{n}') or b'').decode()
        if text.startswith(ta.SD_MARK):
            ours[n] = text
    if not ours:
        return None
    if mode == 'on':
        part.mkdirs(ta.ESP_DIR)
        part.write(ta.ESP_PATH, addon)
    lines = 0
    for n, text in ours.items():
        new = ta.sd_with_addon(text) if mode == 'on' else ta.sd_without_addon(text)
        if mode == 'on':
            new = ta.sd_with_serial(new) if serial else ta.sd_without_serial(new)
        if new != text:
            part.write(f'{ta.SD_ENTRIES}/{n}', new.encode())
        lines += f'initrd /{ta.ESP_PATH}' in new
    if mode != 'on':
        part.delete(ta.ESP_PATH)
        part.rmdir(ta.ESP_DIR)
    return lines


def inner_addon(spec, drives):
    """Before a power-on: the add-on on (or off) every disk of the PC that holds thin-client boot lines."""
    # addon_file: another add-on of the version folder in its place (one built --no-software-render: the kiosk then
    # takes the renderer it finds, as on a real PC, instead of the software one the usual add-on sets)
    src = '/new/' + os.path.basename(spec.get('addon_file') or ADDON_FILE)
    if not os.path.exists(src):
        print('test add-on: none in this version folder (nothing laid on)')
        return
    addon = open(src, 'rb').read()
    mode = spec.get('addon') or 'on'
    if mode == 'keep':
        print('test add-on: the boot lines left as they are (keep)')
        return
    # the serial console only for the cases that read the serial log: an hp case keeps the release's own options
    serial = spec.get('profile') != 'hp'
    for role, path in drives:
        print(f'test add-on: {role} {addon_disk(path, mode, addon, serial=serial)}'
              + ('' if serial or mode != 'on' else ' (no serial console: the release options)'))


def stick_overlay(run, stick_file=None):
    """The PC's stick: a qcow2 over the version folder's stick (stick_file, else stick.img), made at its first use (the
    first power-on, or a read of its boot lines before it); the stick image itself is never written."""
    stick = f'/w/disks/stick-{run}.qcow2'
    if not os.path.exists(stick):
        base = '/new/' + os.path.basename(stick_file or 'stick.img')
        if not os.path.exists(base):
            raise SystemExit(f'no {os.path.basename(base)} in the version folder')
        subprocess.run(['qemu-img', 'create', '-q', '-f', 'qcow2', '-b', base, '-F', 'raw', stick], check=True)
    return stick


def inner_start(spec):
    run, fw, boot, disk, extra = spec['run'], spec['fw'], spec['boot'], spec['disk'], spec['extra']
    tpm = f'/var/lib/swtpm/tc/{run}-tpm'
    args = ['qemu-system-x86_64', '-enable-kvm', '-cpu', 'host,hypervisor=off', '-smp', str(spec.get('cpus', 2)),
            '-m', str(spec.get('mem', 2048)), '-device', 'qemu-xhci,id=xhci', '-device', 'usb-tablet,bus=xhci.0']
    # hypervisor=off: systemd-boot 257 sets no timing variables when it sees a hypervisor (thinclient-menu-generator)
    if fw == 'uefi':
        vars_fd = f'/w/run/{run}-vars.fd'
        if not os.path.exists(vars_fd):
            shutil.copy(OVMF_VARS, vars_fd)
        args += ['-machine', 'q35,smm=on', '-global', 'driver=cfi.pflash01,property=secure,value=on',
                 '-drive', f'if=pflash,format=raw,readonly=on,file={OVMF_CODE}',
                 '-drive', f'if=pflash,format=raw,file={vars_fd}']
        os.makedirs(tpm, exist_ok=True)
        subprocess.run(['swtpm', 'socket', '--tpmstate', f'dir={tpm}', '--ctrl',
                        f'type=unixio,path=/var/lib/swtpm/tc/{run}-swtpm.sock', '--tpm2', '--daemon'], check=True)
        args += ['-chardev', f'socket,id=chrtpm,path=/var/lib/swtpm/tc/{run}-swtpm.sock',
                 '-tpmdev', 'emulator,id=tpm0,chardev=chrtpm', '-device', 'tpm-tis,tpmdev=tpm0']
    else:
        args += ['-machine', 'q35',
                 '-chardev', f'file,id=biosdbg,path=/w/logs/{run}-{spec["stamp"]}.bios.log',
                 '-device', 'isa-debugcon,iobase=0x402,chardev=biosdbg']

    def drive_path(name):
        q = f'/w/disks/{name}.qcow2'
        return q if os.path.exists(q) else f'/w/disks/{name}.img'

    def drive(name):
        q = drive_path(name)
        return f'format={"qcow2" if q.endswith(".qcow2") else "raw"},file={q}'
    sb, db = (1, 2) if boot == 'stick' else (2, 1)
    drives = []
    if boot == 'stick':
        stick = stick_overlay(run, spec.get('stick_file'))
        drives.append(('stick', stick))
    if disk != '-':
        drives.append(('disk', drive_path(disk)))
    if extra != '-':
        drives.append(('second stick', drive_path(extra)))
    inner_addon(spec, drives)   # the test add-on, before every power-on (the thin client rewrites its boot lines)
    if boot == 'stick':
        args += ['-drive', f'if=none,id=stick,format=qcow2,file={stick}',
                 '-device', f'usb-storage,bus=xhci.0,drive=stick,bootindex={sb}']
    if disk != '-':
        args += ['-drive', f'if=none,id=nvme,{drive(disk)}', '-device', f'nvme,serial=TCDISK,drive=nvme,bootindex={db}']
    if extra != '-':
        args += ['-drive', f'if=none,id=extra,{drive(extra)}', '-device', 'usb-storage,bus=xhci.0,drive=extra']
    logf = f'/w/logs/{run}-{spec["stamp"]}.log'
    for f in (f'/w/run/{run}.mon', f'/w/run/{run}.sh', f'/w/run/{run}.qmp', f'/w/run/{run}.qmpev',
              f'/w/run/{run}.events'):
        if os.path.exists(f):
            os.unlink(f)
    shape, zone = profile_args(spec, logf)
    args += ['-netdev', 'user,id=n0,restrict=on', '-device', 'e1000,netdev=n0'] + shape + ['-display', 'none',
             '-monitor', f'unix:/w/run/{run}.mon,server=on,wait=off',
             # QMP: keys pressed and let go one by one (a held Ctrl), and clicks at a place (the browser case)
             '-qmp', f'unix:/w/run/{run}.qmp,server=on,wait=off',
             # a second QMP socket for QEMU's events only (inner qmplog): its SHUTDOWN event says why the PC ended
             '-qmp', f'unix:/w/run/{run}.qmpev,server=on,wait=off',
             '-pidfile', f'/w/run/{run}.pid', '-daemonize', '-name', run]
    if zone:   # QEMU reads its local time (-rtc base=localtime) from TZ
        subprocess.run(['env', f'TZ={zone}'] + args, check=True)
    else:
        subprocess.run(args, check=True)
    subprocess.Popen([sys.executable, '/t/tcpc.py', 'inner', 'qmplog', run], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f'{run} started ({fw}, from {boot}, disk {disk}, extra {extra}, {spec.get("mem", 2048)} MB'
          + (f', profile {spec["profile"]}' if spec.get('profile') else '') + ')')


def profile_args(spec, logf):
    """(QEMU arguments for the screen, the serial ports and the clock; the time zone QEMU runs in, or '') for the PC's
    profile. The usual PC: the serial console in logf (ttyS0) and the test shell (ttyS1), the clock in UTC. The hp
    profile (PROFILES): no port at ttyS0, the test shell alone at ttyS1, the clock in local time, the panel's size."""
    run = spec['run']
    heads = int(spec.get('heads') or 1)
    shell = f'/w/run/{run}.sh'
    hp = spec.get('profile') == 'hp'
    if heads > 1:
        gfx = ['-vga', 'none', '-device', f'virtio-vga,id=video0,max_outputs={heads}']
    elif hp:
        gfx = ['-vga', 'none', '-device', f'VGA,id=video0,edid=on,xres={HP_PANEL[0]},yres={HP_PANEL[1]}']
    else:
        gfx = ['-vga', 'std']
    if hp:
        return gfx + ['-serial', 'none', '-chardev', f'socket,id=tcshell,path={shell},server=on,wait=off',
                      '-device', 'isa-serial,chardev=tcshell,index=1',
                      '-rtc', 'base=localtime,clock=host'], HP_TZ
    return gfx + ['-serial', f'file:{logf}', '-serial', f'unix:{shell},server=on,wait=off'], ''


def inner_vars(run, action, rest):
    fd, new = f'/w/run/{run}-vars.fd', f'/w/run/{run}-vars.fd.new'
    if _alive(run):
        sys.exit(f'{run} is on: its firmware file is written only while it is off')
    if not os.path.exists(fd):
        shutil.copy(OVMF_VARS, fd)
    if action == 'set':
        js = f'/w/run/{run}-vars.json'
        with open(js, 'w') as f:
            f.write(tclib.fw_vars_json(json.loads(rest[0])))
        cmd = ['virt-fw-vars', '-i', fd, '-o', new, '--set-json', js]
    else:
        cmd = ['virt-fw-vars', '-i', fd, '-o', new]
        for n in rest:
            cmd += ['--delete', n]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f'virt-fw-vars: {p.stderr.strip()[-300:]}')
    os.replace(new, fd)
    print(f'{action}: {", ".join(json.loads(rest[0]) if action == "set" else rest)}')


def highlight_bands(im):
    """The rows of each light bar (a highlighted menu line: dark text on a light bar) in a greyscale screen: a row
    counts when over a fifth of it is light; a bar is 8 to 48 rows high."""
    w, h = im.size
    px = im.load()
    light = [sum(1 for x in range(0, w, 2) if px[x, y] > 128) * 2 > w // 5 for y in range(h)]
    bands, y = [], 0
    while y < h:
        if light[y]:
            top = y
            while y < h and light[y]:
                y += 1
            if 8 <= y - top <= 48:
                bands.append((top, y))
        y += 1
    return bands


def highlighted_lines(im, tmp):
    """The text of each highlighted line, read alone: inside a frame (GRUB's menu) tesseract skips the light bar in
    the whole-screen readings, so "*Windows" as GRUB's default line was not read at all."""
    from PIL import ImageOps
    out = []
    w, _ = im.size
    px = im.load()
    for top, bottom in highlight_bands(im):
        lit = [x for x in range(w) if px[x, top + 1] > 128]
        left, right = lit[0], lit[-1] + 1
        bar = im.crop((left, top, right, bottom)).point(lambda v: 0 if v < 90 else 255)
        ImageOps.expand(bar, border=8, fill=255).resize(((right - left + 16) * 3, (bottom - top + 16) * 3)).save(tmp)
        p = subprocess.run(['tesseract', tmp, '-', '--psm', '7'], capture_output=True, text=True)
        if p.stdout.strip():
            out.append(p.stdout.strip())
    return out


def inner_ocr(run, label):
    """As shown, and a two-level copy where the chosen (highlighted) line reads as plain text: the union."""
    from PIL import Image
    png = f'/w/shots/{run}-{label}.png'
    prep = f'/w/run/ocr-{run}.png'
    im = Image.open(png).convert('L')
    w, h = im.size
    im.point(lambda v: 0 if v < 90 else 255).resize((w * 2, h * 2)).save(prep)
    texts = []
    for src in (png, prep):
        p = subprocess.run(['tesseract', src, '-'], capture_output=True, text=True)
        texts.append(p.stdout)
    texts += highlighted_lines(im, f'/w/run/ocr-{run}-bar.png')
    out = '\n'.join(texts)
    with open(f'/w/shots/{run}-{label}.txt', 'w') as f:
        f.write(out)
    print(out)


def inner_bootlines(run, stick_file=''):
    """The stick's boot lines (systemd-boot entries, GRUB's menus), the unique IDs of its partitions (a stick's first good start gives
    it its own, then rewrites its boot lines) and the entries' dates, as JSON (read only)."""
    sys.path.insert(0, '/m')
    import test_addon as ta
    stick = stick_overlay(run, stick_file)   # before the first start too: made here as a start would
    with raw_view(stick) as raw:
        esp = ta.Esp(raw)
        entries = {n: (esp.read(f'{ta.SD_ENTRIES}/{n}') or b'').decode(errors='replace') for n in ta._entries(esp)}
        grub = {m: esp.read(m).decode(errors='replace') for m in ta.GRUB_MENUS if esp.read(m) is not None}
        r = esp._m('mdir', '-i', esp.image, f'::{ta.SD_ENTRIES}', check=False)
        dates = [' '.join(line.split()) for line in r.stdout.decode(errors='replace').splitlines() if 'conf' in line]
        with open(raw, 'rb') as f:
            f.seek(512)
            head = f.read(92)
            lba, count, size = struct.unpack_from('<QII', head, 72)
            f.seek(lba * 512)
            table = f.read(count * size)
    ids = [table[i * size + 16:i * size + 32].hex() for i in range(count) if table[i * size:i * size + 16] != bytes(16)]
    print(json.dumps({'entries': entries, 'grub': grub, 'part_ids': ids, 'dates': dates}))


def inner_qmplog(run, tries=50, folder='/w/run'):
    """QEMU's events, one JSON line each, into /w/run/RUN.events until QEMU ends (its SHUTDOWN event comes last:
    PC.end_reason). Started by inner_start, detached; the container's init reaps it."""
    s = socket.socket(socket.AF_UNIX)
    for _ in range(tries):
        try:
            s.connect(f'{folder}/{run}.qmpev')
            break
        except OSError:
            time.sleep(0.1)
    else:
        return
    s.sendall(b'{"execute": "qmp_capabilities"}\n')
    with open(f'{folder}/{run}.events', 'ab', buffering=0) as out:
        buf = b''
        while True:
            try:
                chunk = s.recv(65536)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                if b'"event"' in line:
                    out.write(line.strip() + b'\n')


def inner(argv):
    op, rest = argv[0], argv[1:]
    if op == 'start':
        inner_start(json.loads(rest[0]))
    elif op == 'alive':
        sys.exit(0 if _alive(rest[0]) else 1)
    elif op == 'qmplog':
        inner_qmplog(rest[0])
    elif op == 'kill':
        pid = _pid(rest[0])
        if pid and _alive(rest[0]):
            os.kill(pid, 9)
    elif op == 'tpmstop':
        subprocess.run(['pkill', '-f', f'swtpm socket --tpmstate dir=/var/lib/swtpm/tc/{rest[0]}-tpm'])
    elif op == 'vars':
        inner_vars(rest[0], rest[1], rest[2:])
    elif op == 'ocr':
        inner_ocr(rest[0], rest[1])
    elif op == 'bootlines':
        inner_bootlines(rest[0], rest[1] if len(rest) > 1 else '')
    else:
        sys.exit(f'unknown inner op {op}')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'inner':
        inner(sys.argv[2:])
    else:
        sys.exit('tcpc.py is used by tccases.py (inner OP ... inside the tools container)')
