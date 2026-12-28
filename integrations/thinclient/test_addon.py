#!/usr/bin/env python3
"""The test add-on: what only a test stick loads (P303, part B "build once"; owner, 19 December 2026: "go, all six as
recommended", decision 2).

One image is built, with the production profile's public update keys. Its six release files (vmlinuz, initrd.img,
filesystem.squashfs, filesystem.squashfs.chunks, install.tar, boot.tar) are what is tested and, byte for byte, what is
signed and released. What a test needs on top of them is a small second start-up image, tc-test-addon.img (a cpio
archive), which a test stick's boot lines load next to the release start-up image (systemd-boot's lines before it,
so the vault seal's PCR 9 prediction holds; GRUB's after it). Linux unpacks both into the same start-up file system.
The add-on carries:

  /etc/thinclient/update-keyring-test.gpg   the throwaway test key's PUBLIC part. The start-time image check
                                            (tc-verify-slot) reads /etc/thinclient/update-keyring*.gpg, so a slot whose
                                            list is signed with the test key is "verified" next to the production key.
  /scripts/live-bottom/ORDER and            a step initramfs-tools runs once the system is mounted (live-boot's
  /scripts/live-bottom/thinclient-test-addon  live-bottom; the release start-up image has no such folder). It writes into
                                            the running system's memory layer only:
                                              the test shell (a root shell on the second serial port, ttyS1) and its
                                              link, as the harness used before (singletest-shell.service);
                                              the test key added to the running system's update keyring, so an update
                                              signed with the test key is taken (memory only);
                                              kiosk-test.env with WLR_RENDERER=pixman (a virtual PC has no GPU), unless
                                              the add-on is built with --no-software-render;
                                              /run/thinclient-test-addon, and a line on the console saying it is a
                                              TEST start;
                                              singletest-monitors.service: on a virtual PC whose graphics have more
                                              than one output (QEMU's virtio-gpu, ports named "Virtual-N"), every
                                              such port is marked connected before thinclient-host decides about
                                              desks. QEMU reports only the first output as connected while no
                                              viewer shows the others; a desks PC has two monitors plugged in, and
                                              this stands in for the second one. Real ports are never named so.
The applier also adds the serial console to a test stick's boot lines (TEST_SERIAL: console=tty0
console=ttyS0,115200n8 systemd.journald.forward_to_console=1), so the rounds read the kernel and the journal on the
virtual PC's first serial port while the release profile keeps serial_log off (owner's decision, 28 December 2026: a
stick a person gets shows everything on its screen; the serial log only on test copies, one build). A line that already
has console=ttyS0 (an image built with serial_log on) is left as it is. Like the add-on's initrd line, the thin client's
own rewrite of its boot lines drops it; the harness applies again before every power-on.
Nothing is written to a slot, a release file or the stick's system. The production image has no switch for the add-on
and no copy of it: without the second start-up image the PC starts exactly the released files. An extra system layer
(a second squashfs) is not used: tc-verify-slot refuses any layer its signed list does not name (exit 6).

Commands (the harness's; never the release scripts'):
  test_addon.py build --test-keyring PUBLIC.gpg --out tc-test-addon.img [--no-software-render]
  test_addon.py apply DISK --addon tc-test-addon.img [--no-serial]
                                                       lay the add-on on a stick (or a PC disk in the stick's layout)
                                                       and add it to every thin-client boot line, systemd-boot's and
                                                       GRUB's; run it again before each power-on, because the thin
                                                       client rewrites its boot lines (an update, a new boot set)
  test_addon.py remove DISK                            take it off again: the disk then starts the release files only
  test_addon.py status DISK                            "add-on: on (N lines)" or "add-on: off"
DISK is a raw image file or a block device (for a qcow2 disk: qemu-nbd). The stick's EFI partition (TC_EFI) is found
by its GPT name and edited with mtools (mcopy, mtype, mdel), so no mount and no root are needed for a file.

Not covered: the office desktop's layout (TC_DATA as systemd-boot's XBOOTLDR partition); its cases keep a test image
of their own until the harness handles that layout.

Written with AI assistance (Claude Code).
"""
import argparse
import io
import os
import re
import struct
import subprocess
import sys
import tempfile

ADDON_NAME = 'tc-test-addon.img'
ESP_DIR = 'EFI/thinclient/test'                      # where the add-on lies on a test stick's EFI partition
ESP_PATH = f'{ESP_DIR}/{ADDON_NAME}'
TEST_KEYRING = 'etc/thinclient/update-keyring-test.gpg'
STEP = 'scripts/live-bottom/thinclient-test-addon'
ORDER = 'scripts/live-bottom/ORDER'
SHELL_UNIT = 'singletest-shell.service'
MONITORS_UNIT = 'singletest-monitors.service'
MARK_RUN = '/run/thinclient-test-addon'
SD_MARK = '# thinclient-sdboot'
SD_ENTRIES = 'loader/entries'
GRUB_MENUS = ('EFI/thinclient/boot/current/menu.cfg', 'EFI/thinclient/boot/next/menu.cfg',
              'EFI/thinclient/boot/prev/menu.cfg')
GRUB_SET = 'set tcaddon="$tcesp/EFI/thinclient/test/tc-test-addon.img"; export tcaddon   # P303 test add-on\n'
GRUB_INITRD = re.compile(r'initrd /initrd\.img(?! \$tcaddon)')
TEST_SERIAL = 'console=tty0 console=ttyS0,115200n8 systemd.journald.forward_to_console=1'
GRUB_LINUX = re.compile(r'(linux /\S*vmlinuz )')   # a stick's (/vmlinuz) and an office desktop's (/$tcdir/vmlinuz)
EPOCH = 315532800                                     # the same bytes at every build (1 January 1980, as the tars)

# Every path the add-on brings: the cleanliness scan (release_scan.py) refuses any of them in a release file.
ADDON_PATHS = ('etc/thinclient/update-keyring-test.gpg', 'scripts/live-bottom', ORDER, STEP)
RUNNING_PATHS = ('etc/systemd/system/singletest-shell.service',
                 'etc/systemd/system/multi-user.target.wants/singletest-shell.service',
                 'etc/systemd/system/singletest-monitors.service',
                 'etc/systemd/system/multi-user.target.wants/singletest-monitors.service')

SHELL_UNIT_TEXT = """[Unit]
Description=Test shell on the second serial port (P303 test add-on: test sticks only, in memory)
[Service]
ExecStart=/bin/bash --norc --noprofile -i
StandardInput=tty
StandardOutput=tty
StandardError=tty
TTYPath=/dev/ttyS1
TTYReset=yes
Restart=always
Environment=PS1=
[Install]
WantedBy=multi-user.target
"""

# A virtual PC's second monitor (see the module text): the kernel's own switch for a port (writing "on" to the port's
# status forces it connected), only for QEMU's virtio-gpu ports, waiting up to 20 s for the graphics driver. "$$" is
# systemd's escape for the shell's "$".
MONITORS_UNIT_TEXT = """[Unit]
Description=Test: the virtual PC's further monitor outputs marked connected (P303 test add-on: test sticks only)
DefaultDependencies=no
After=systemd-udev-trigger.service
Before=thinclient-host-mode.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'for i in $$(seq 40); do ls /sys/class/drm/card*-Virtual-*/status >/dev/null 2>&1 && break; sleep 0.5; done; n=$$(ls -d /sys/class/drm/card*-Virtual-* 2>/dev/null | wc -l); [ "$$n" -gt 1 ] || exit 0; for s in /sys/class/drm/card*-Virtual-*/status; do [ "$$(cat $$s)" = connected ] || { echo on > $$s; echo "TEST: $$s marked connected (virtual PC)"; }; done'
[Install]
WantedBy=multi-user.target
"""

ORDER_TEXT = '/scripts/live-bottom/thinclient-test-addon "$@"\n[ -e /conf/param.conf ] && . /conf/param.conf\n'


def step_text(software_render=True):
    """The live-bottom step (busybox sh, in the start-up image): writes into the mounted system's memory layer."""
    render = ("printf 'WLR_RENDERER=pixman\\n' > \"$R/etc/thinclient/kiosk-test.env\"\n"
              if software_render else '')
    return f"""#!/bin/sh
# P303 test add-on: only a test stick loads it (a second start-up image). Writes into the running system's memory
# layer only; the slot, the stick and the release files are not touched. Written with AI assistance (Claude Code).
PREREQ=""
case "$1" in prereqs) echo "$PREREQ"; exit 0 ;; esac
R="${{rootmnt:-/root}}"
if [ ! -d "$R/etc/thinclient" ]; then
\techo "TEST add-on: no thin-client system mounted at $R; nothing added" > /dev/console
\texit 0
fi
mkdir -p "$R/etc/systemd/system/multi-user.target.wants"
cat > "$R/etc/systemd/system/{SHELL_UNIT}" <<'UNIT'
{SHELL_UNIT_TEXT}UNIT
ln -sf ../{SHELL_UNIT} "$R/etc/systemd/system/multi-user.target.wants/{SHELL_UNIT}"
cat > "$R/etc/systemd/system/{MONITORS_UNIT}" <<'UNIT'
{MONITORS_UNIT_TEXT}UNIT
ln -sf ../{MONITORS_UNIT} "$R/etc/systemd/system/multi-user.target.wants/{MONITORS_UNIT}"
if [ -s "$R/etc/thinclient/update-keyring.gpg" ]; then
\tcat "$R/etc/thinclient/update-keyring.gpg" /{TEST_KEYRING} > "$R/etc/thinclient/update-keyring.gpg.test"
else
\tcat /{TEST_KEYRING} > "$R/etc/thinclient/update-keyring.gpg.test"
fi
chmod 644 "$R/etc/thinclient/update-keyring.gpg.test"
mv "$R/etc/thinclient/update-keyring.gpg.test" "$R/etc/thinclient/update-keyring.gpg"
{render}echo "test add-on (P303)" > {MARK_RUN}
echo "TEST start: test add-on loaded (test shell on ttyS1, test update key, memory only). Not a release." > /dev/console
exit 0
"""


# --- cpio (newc), the format Linux unpacks into the start-up file system ---------------------------------------------

def _cpio_entry(name, mode, data=b'', ino=1):
    name_b = name.encode() + b'\0'
    head = b'070701' + b''.join(f'{v:08X}'.encode() for v in (
        ino, mode, 0, 0, 1, EPOCH, len(data), 0, 0, 0, 0, len(name_b), 0))
    out = head + name_b
    out += b'\0' * (-len(out) % 4)
    out += data
    out += b'\0' * (-len(out) % 4)
    return out


def cpio(entries):
    """newc archive bytes from [(path, mode, data or None for a folder)], the trailer, padded to 512 bytes."""
    out = b''
    for ino, (path, mode, data) in enumerate(entries, start=1):
        if data is None:
            out += _cpio_entry(path, 0o040000 | mode, b'', ino)
        else:
            out += _cpio_entry(path, 0o100000 | mode, data, ino)
    out += _cpio_entry('TRAILER!!!', 0, b'', 0)
    return out + b'\0' * (-len(out) % 512)


def read_cpio(blob):
    """{path: (mode, data)} from one or more concatenated uncompressed newc archives (zero padding between them)."""
    files, pos = {}, 0
    while pos + 110 <= len(blob):
        if blob[pos:pos + 6] != b'070701':
            if blob[pos:pos + 4] == b'\0\0\0\0':
                pos += 4
                continue
            raise ValueError(f'not a newc cpio archive at byte {pos}')
        fields = [int(blob[pos + 6 + 8 * i:pos + 14 + 8 * i], 16) for i in range(13)]
        mode, size, namesize = fields[1], fields[6], fields[11]
        name = blob[pos + 110:pos + 110 + namesize - 1].decode('utf-8', 'replace')
        pos += 110 + namesize
        pos += -pos % 4
        data = blob[pos:pos + size]
        pos += size
        pos += -pos % 4
        if name != 'TRAILER!!!':
            files[name.lstrip('./') or '.'] = (mode, data)
    return files


def packet_tag(blob):
    """The OpenPGP packet tag of the first packet (6 public key, 5 secret key, 7 secret subkey), or None."""
    if not blob or not blob[0] & 0x80:
        return None
    return blob[0] & 0x3f if blob[0] & 0x40 else (blob[0] >> 2) & 0x0f


def build_addon(test_keyring, software_render=True):
    """The add-on's bytes. test_keyring: the test key's public keyring (never a private key)."""
    if not test_keyring:
        raise ValueError('--test-keyring is empty')
    if b'PRIVATE KEY' in test_keyring or packet_tag(test_keyring) in (5, 7):
        raise ValueError('--test-keyring holds a secret key: give the public key only (gpg --export)')
    if packet_tag(test_keyring) != 6:
        raise ValueError('--test-keyring is not a binary public keyring (gpg --export, not --armor)')
    return cpio([
        ('etc', 0o755, None),
        ('etc/thinclient', 0o755, None),
        (TEST_KEYRING, 0o644, test_keyring),
        ('scripts', 0o755, None),
        ('scripts/live-bottom', 0o755, None),
        (ORDER, 0o644, ORDER_TEXT.encode()),
        (STEP, 0o755, step_text(software_render).encode()),
    ])


# --- the stick's EFI partition, found by its GPT name -----------------------------------------------------------------

def gpt_partitions(disk):
    """{name: (first byte, size in bytes)} from a disk image's (or device's) GPT, sectors of 512 bytes."""
    with open(disk, 'rb') as f:
        f.seek(512)
        head = f.read(92)
        if head[:8] != b'EFI PART':
            raise ValueError(f'{disk}: no GPT')
        lba, count, size = struct.unpack_from('<QII', head, 72)
        f.seek(lba * 512)
        table = f.read(count * size)
    out = {}
    for i in range(count):
        e = table[i * size:(i + 1) * size]
        if e[:16] == bytes(16):
            continue
        first, last = struct.unpack_from('<QQ', e, 32)
        name = e[56:128].decode('utf-16-le').split('\0', 1)[0]
        out.setdefault(name, (first * 512, (last - first + 1) * 512))
    return out


class Esp:
    """The TC_EFI partition of a disk, through mtools (img@@offset)."""

    def __init__(self, disk, run=subprocess.run):
        parts = gpt_partitions(disk)
        if 'TC_EFI' not in parts:
            raise ValueError(f'{disk}: no TC_EFI partition (not a thin-client stick or disk)')
        self.image = f'{disk}@@{parts["TC_EFI"][0]}'
        self.run = run

    def _m(self, *args, data=None, check=True):
        env = dict(os.environ, MTOOLS_SKIP_CHECK='1')
        return self.run(list(args), input=data, capture_output=True, env=env, check=check)

    def read(self, path):
        r = self._m('mtype', '-i', self.image, f'::{path}', check=False)
        return r.stdout if r.returncode == 0 else None

    def write(self, path, data):
        with tempfile.NamedTemporaryFile(delete=False) as t:
            t.write(data)
        try:
            self._m('mcopy', '-o', '-i', self.image, t.name, f'::{path}')
        finally:
            os.unlink(t.name)

    def mkdirs(self, path):
        parts = path.split('/')
        for i in range(1, len(parts) + 1):
            self._m('mmd', '-i', self.image, '::' + '/'.join(parts[:i]), check=False)

    def delete(self, path):
        self._m('mdel', '-i', self.image, f'::{path}', check=False)

    def rmdir(self, path):
        self._m('mrd', '-i', self.image, f'::{path}', check=False)

    def listdir(self, path):
        r = self._m('mdir', '-b', '-i', self.image, f'::{path}', check=False)
        if r.returncode != 0:
            return []
        return [line.rstrip('/').rsplit('/', 1)[-1] for line in r.stdout.decode(errors='replace').splitlines()
                if line.strip()]


# --- the boot lines ---------------------------------------------------------------------------------------------------

def sd_with_addon(text):
    """A systemd-boot entry of ours with the add-on as its FIRST initrd (only lines that start a thin-client slot).

    First, not last (23 December 2026): systemd-boot pads every initrd but the last to 4 bytes when it joins them,
    and the vault seal's prediction of PCR 9 (thinclient-stick seal_starts) joins them without padding. The add-on is
    a cpio archive padded to 512 bytes, so with it first no padding is added and the prediction holds whatever the
    size of the release initrd.img (b91c841's is 2 bytes over a multiple of 4). The add-on brings only files the
    release start-up image does not have (its folders etc, etc/thinclient and scripts are folders there too), so
    Linux unpacking it first loses nothing. GRUB's lines are unchanged (the add-on stays after initrd.img there)."""
    if not text.startswith(SD_MARK) or '\ninitrd ' not in text or f'initrd /{ESP_PATH}' in text:
        return text
    lines = text.splitlines(keepends=True)
    first = min(i for i, line in enumerate(lines) if line.startswith('initrd '))
    lines.insert(first, f'initrd /{ESP_PATH}\n')
    return ''.join(lines)


def sd_without_addon(text):
    text = ''.join(line for line in text.splitlines(keepends=True) if line.strip() != f'initrd /{ESP_PATH}')
    return sd_without_serial(text)


def sd_without_serial(text):
    return ''.join(line.replace(f' {TEST_SERIAL}\n', '\n') if line.startswith('options ') else line
                   for line in text.splitlines(keepends=True))


def sd_with_serial(text):
    """A systemd-boot entry of ours with the serial console at the end of its options line (TEST_SERIAL): only an entry
    the add-on goes into (sd_with_addon's own rule), so the vault seal's prediction, made from the entry as it is on
    the disk, sees the same line the start measures."""
    if not text.startswith(SD_MARK) or '\ninitrd ' not in text:
        return text
    out = []
    for line in text.splitlines(keepends=True):
        if line.startswith('options ') and 'console=ttyS0' not in line:
            line = f'{line.rstrip(chr(10))} {TEST_SERIAL}\n'
        out.append(line)
    return ''.join(out)


def grub_with_addon(text):
    """GRUB's stick menu (BIOS PCs) with the add-on on each thin-client line's initrd command."""
    if 'initrd /initrd.img' not in text:
        return text
    if GRUB_SET not in text:
        first, _, rest = text.partition('\n')
        text = first + '\n' + GRUB_SET + rest if first.startswith('#') else GRUB_SET + text
    return GRUB_INITRD.sub('initrd /initrd.img $tcaddon', text)


def grub_without_addon(text):
    text = text.replace(GRUB_SET, '').replace('initrd /initrd.img $tcaddon', 'initrd /initrd.img')
    return grub_without_serial(text)


def grub_with_serial(text):
    """A GRUB menu of ours (a stick's, or an office desktop's) with the serial console first on each thin-client kernel
    line that has none (TEST_SERIAL)."""
    out = []
    for line in text.splitlines(keepends=True):
        if 'console=ttyS0' not in line:
            line = GRUB_LINUX.sub(lambda m: f'{m.group(1)}{TEST_SERIAL} ', line, count=1)
        out.append(line)
    return ''.join(out)


def grub_without_serial(text):
    return re.sub(GRUB_LINUX.pattern + re.escape(TEST_SERIAL + ' '), lambda m: m.group(1), text)


def _entries(esp):
    return [n for n in esp.listdir(SD_ENTRIES) if n.endswith('.conf')]


def apply(disk, addon, run=subprocess.run, serial=True):
    """Lay the add-on on the disk's EFI partition and add it, with the serial console (TEST_SERIAL), to every
    thin-client boot line (serial=False: the add-on only, the release's own options; the hp profile's cases).
    Returns lines changed."""
    esp = Esp(disk, run)
    esp.mkdirs(ESP_DIR)
    esp.write(ESP_PATH, addon)
    changed = 0
    for name in _entries(esp):
        old = (esp.read(f'{SD_ENTRIES}/{name}') or b'').decode()
        new = sd_with_addon(old)
        new = sd_with_serial(new) if serial else sd_without_serial(new)   # serial=False: an earlier apply's taken off
        if new != old:
            esp.write(f'{SD_ENTRIES}/{name}', new.encode())
            changed += 1
    for path in GRUB_MENUS:
        old = esp.read(path)
        if old is None:
            continue
        new = grub_with_addon(old.decode())
        new = grub_with_serial(new) if serial else grub_without_serial(new)
        if new != old.decode():
            esp.write(path, new.encode())
            changed += 1
    return changed


def remove(disk, run=subprocess.run):
    """Take the add-on off: the boot lines lose it and the serial console it added, the file goes. Returns lines
    changed."""
    esp = Esp(disk, run)
    changed = 0
    for name in _entries(esp):
        old = (esp.read(f'{SD_ENTRIES}/{name}') or b'').decode()
        new = sd_without_addon(old)
        if new != old:
            esp.write(f'{SD_ENTRIES}/{name}', new.encode())
            changed += 1
    for path in GRUB_MENUS:
        old = esp.read(path)
        if old is None:
            continue
        new = grub_without_addon(old.decode())
        if new != old.decode():
            esp.write(path, new.encode())
            changed += 1
    esp.delete(ESP_PATH)
    esp.rmdir(ESP_DIR)
    return changed


def status(disk, run=subprocess.run):
    """(file there, number of boot lines that load it)."""
    esp = Esp(disk, run)
    lines = sum(1 for n in _entries(esp) if f'initrd /{ESP_PATH}' in (esp.read(f'{SD_ENTRIES}/{n}') or b'').decode())
    for path in GRUB_MENUS:
        lines += (esp.read(path) or b'').decode().count('initrd /initrd.img $tcaddon')
    return esp.read(ESP_PATH) is not None, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build')
    b.add_argument('--test-keyring', required=True)
    b.add_argument('--out', required=True)
    b.add_argument('--no-software-render', action='store_true')
    a = sub.add_parser('apply')
    a.add_argument('disk')
    a.add_argument('--addon', required=True)
    a.add_argument('--no-serial', action='store_true', help='leave the options as they are (no TEST_SERIAL)')
    r = sub.add_parser('remove')
    r.add_argument('disk')
    s = sub.add_parser('status')
    s.add_argument('disk')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'build':
            data = build_addon(open(args.test_keyring, 'rb').read(), not args.no_software_render)
            tmp = args.out + '.part'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, args.out)
            print(f'test add-on: {args.out} ({len(data)} bytes; test key public part, test shell, '
                  f'{"software renderer" if not args.no_software_render else "no software renderer"})')
        elif args.cmd == 'apply':
            n = apply(args.disk, open(args.addon, 'rb').read(), serial=not args.no_serial)
            on, lines = status(args.disk)
            print(f'test add-on: on ({lines} boot lines load it; {n} changed now)')
            if not on or lines == 0:
                print('test add-on: no thin-client boot line found', file=sys.stderr)
                return 1
        elif args.cmd == 'remove':
            n = remove(args.disk)
            on, lines = status(args.disk)
            print(f'test add-on: off ({n} boot lines changed)' if not on and not lines
                  else f'test add-on: STILL ON ({lines} lines)')
            return 0 if not on and not lines else 1
        else:
            on, lines = status(args.disk)
            print(f'test add-on: on ({lines} lines)' if on or lines else 'test add-on: off')
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f'test_addon.py: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
