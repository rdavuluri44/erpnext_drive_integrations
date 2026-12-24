"""The PC's clock on a PC that also has Windows, and the time from the network at every start.

Found 21 December 2026 on a laptop with the thin client installed next to Windows: its report lines were stamped about
5.5 hours ahead (IST is UTC+5:30). Windows keeps the PC's hardware clock (the RTC) in local time; Linux, and the
thin client until now, read it as UTC. The owner, 21 December 2026: "detect and correct time to local in next
update"; the approach agreed 22 December 2026:

  - on a PC where Windows is present, the hardware clock is read as local time (the image's time zone) and never
    written, so Windows' own clock is left as Windows keeps it;
  - on a PC with the thin client only, the hardware clock stays UTC, as before;
  - then, at every start, the time comes from the network: the usual internet time (systemd-timesyncd), and when that
    does not answer within clock.server_wait_seconds, the time our own server gives over its normal secure
    connection (the Date of an HTTPS answer, the certificate checked as for any other request).

"Never written" holds because /etc/adjtime says LOCAL before systemd-timesyncd starts: timesyncd then keeps the
kernel's "unsynchronised" flag set, so the kernel's 11-minute copy of the system time into the hardware clock never
runs (systemd v257, timesyncd-manager.c, manager_adjust_clock). Setting the clock from our server (clock_settime)
sets the same flag. Nothing in the image runs hwclock.

What counts as Windows being present (read-only, without mounting anything): a partition on one of the PC's own disks
(not removable, not USB) that is a Microsoft reserved or Windows recovery partition by its GPT type, or holds NTFS or
BitLocker. blkid probes each partition itself, so the answer does not wait for udev's database.

Used by thinclient-clock (the two start steps). Written with AI assistance (Claude Code).
"""
import datetime
import email.utils
import os
import re

MSR_TYPE = 'e3c9e316-0b5c-4db8-817d-f92df00215ae'      # Microsoft reserved (every GPT Windows install has one)
WINRE_TYPE = 'de94bba4-06d1-4d40-a16a-bfd50179d6ac'    # Windows recovery
WINDOWS_PART_TYPES = {MSR_TYPE, WINRE_TYPE}
WINDOWS_FS = {'ntfs', 'bitlocker'}
SKIP_DISKS = ('loop', 'ram', 'zram', 'sr', 'fd', 'dm-', 'md', 'nbd', 'mmcblk0boot', 'mmcblk1boot')
ADJTIME = {'UTC': '0.0 0 0.0\n0\nUTC\n', 'LOCAL': '0.0 0 0.0\n0\nLOCAL\n'}
# The clock is set from our server only when it is off by more than this: an HTTP Date has whole seconds, and the
# answer's round trip adds its own part.
SERVER_STEP_SECONDS = 3


def blkid_fields(text):
    """`blkid -p -o export` output as a dict (KEY=value lines)."""
    out = {}
    for line in (text or '').splitlines():
        key, sep, value = line.partition('=')
        if sep:
            out[key.strip()] = value.strip()
    return out


def is_windows_part(fields):
    """True for a partition that only a Windows PC has (fields as blkid -p gives them)."""
    return ((fields.get('PART_ENTRY_TYPE') or '').lower() in WINDOWS_PART_TYPES
            or (fields.get('TYPE') or '').lower() in WINDOWS_FS)


def own_disks(sys_block):
    """The PC's own disks under /sys/block: not removable, not USB, not loop, RAM, optical or device-mapper."""
    out = []
    try:
        names = sorted(os.listdir(sys_block))
    except OSError:
        return out
    for name in names:
        if name.startswith(SKIP_DISKS):
            continue
        base = os.path.join(sys_block, name)
        if read_text(os.path.join(base, 'removable')).strip() == '1':
            continue
        if '/usb' in os.path.realpath(base).replace(os.sep, '/'):
            continue
        out.append(name)
    return out


def partitions(sys_block, disk):
    """The partition names of one disk (the folders under /sys/block/<disk> that have a 'partition' file)."""
    base = os.path.join(sys_block, disk)
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    return [n for n in names if n.startswith(disk) and os.path.exists(os.path.join(base, n, 'partition'))]


def windows_present(sys_block, probe):
    """The first Windows partition found on the PC's own disks ('/dev/sda3'), or '' when there is none. `probe` takes a
    device path and returns blkid's export text ('' when it cannot be read)."""
    for disk in own_disks(sys_block):
        for part in partitions(sys_block, disk):
            dev = '/dev/' + part
            if is_windows_part(blkid_fields(probe(dev))):
                return dev
    return ''


def read_text(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return ''


def mode_for(windows_dev):
    """'LOCAL' where Windows is present, 'UTC' on a PC with the thin client only."""
    return 'LOCAL' if windows_dev else 'UTC'


def rtc_as_local(since_epoch, zone):
    """The real time (seconds since 1970, UTC) when the hardware clock holds local time in `zone`.

    The kernel's since_epoch reads the hardware clock's fields as UTC. Those fields are really the wall clock in
    `zone`, so they are taken as such and turned into UTC. `zone` is a tzinfo (zoneinfo.ZoneInfo)."""
    wall = datetime.datetime.fromtimestamp(int(since_epoch), datetime.timezone.utc).replace(tzinfo=None)
    return int(wall.replace(tzinfo=zone).timestamp())


def http_date(value):
    """An HTTP Date header as seconds since 1970 (UTC), or None when it is missing or not a date."""
    if not value:
        return None
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.timestamp()


def server_time(date_seconds, sent, received):
    """Our server's time at `received` (local monotonic-free wall clock readings of this PC): the Date header is the
    whole second in which the server answered; half a second plus half the round trip brings it to the moment the
    answer arrived."""
    return date_seconds + 0.5 + max(received - sent, 0) / 2.0


def needs_step(offset):
    return abs(offset) > SERVER_STEP_SECONDS


HTTPS = re.compile(r'^https://[^/\s]+')


def server_urls(settings_source, desk_url, update_url):
    """The addresses of our own servers to ask for the time, in order, https only, without repeats: the settings
    file's (the one every start fetches), the Desk's, the updates'."""
    out = []
    for url in (settings_source, desk_url, update_url):
        url = (url or '').strip()
        if url and HTTPS.match(url) and url not in out:
            out.append(url)
    return out
