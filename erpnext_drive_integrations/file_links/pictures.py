"""The small picture on a file's card (P182): made by `picture_child.py` in a process of its own, two at once on the site and one for each person.
A made one is kept under a keyed hash in `private/card_pictures`, outside the files and the backup, for `card_picture_days`."""
import hashlib
import hmac
import os
import subprocess
import sys
import time
from contextlib import contextmanager

import frappe

from erpnext_drive_integrations.file_links import quiet, rules, service

SIDE, PIXELS = 256, 80_000_000
MEMORY_MB, CPU_SECONDS, SECONDS = 1024, 10, 20
AT_ONCE = 2
MOST = 512 * 1024       # a picture of 256 by 256 pixels is far smaller
LATE_SECONDS = 86400    # a file whose maker was stopped is left alone for a day
WAIT = 3                # seconds a client waits before it asks again
KINDS = frozenset(('pdf', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'tiff'))      # by the file's bytes (`kinds.family`)
_CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'picture_child.py')


class Stopped(Exception):
    """The maker ran out of its time or was killed: perhaps the file, perhaps a busy server."""


class Busy(Exception):
    """Two others are being made, or one for this person."""


def _folder(make=False):
    folder = frappe.get_site_path('private', 'card_pictures')
    if make:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def _path(sha256):
    name = hmac.new(rules._key(service.secret(), 'card-picture'), str(sha256).encode(), hashlib.sha256).hexdigest()
    return os.path.join(_folder(), name)


def kept(sha256):
    """The picture, b'' when this file is known to have none, or None when nobody has tried."""
    path = _path(sha256)
    try:
        with open(path, 'rb') as stream:
            found = stream.read()
        os.utime(path)
        return found
    except OSError:
        pass
    try:        # not renewed by a look
        return b'' if time.time() - os.stat(path + '.stopped').st_mtime < LATE_SECONDS else None
    except OSError:
        return None


def leave(sha256):
    """The maker was stopped at this content: nobody tries again for a day."""
    _folder(make=True)
    with open(_path(sha256) + '.stopped', 'wb'):
        pass


def keep(sha256, found):
    _folder(make=True)
    path = _path(sha256)
    part = f'{path}.{os.getpid()}-{time.monotonic_ns()}'
    with open(part, 'xb') as stream:
        stream.write(found)
    os.replace(part, path)


def _lock(name):
    """A lock of the kernel's, or None at once when somebody has it. It ends with the process. Not Frappe's `filelock`: that writes an
    Error Log row each time it is busy, and busy is nothing unusual here."""
    import fcntl
    folder = frappe.get_site_path('locks')
    os.makedirs(folder, exist_ok=True)
    held = os.open(os.path.join(folder, f'card-picture-{name}.lock'), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(held)
        return None
    except BaseException:
        os.close(held)
        raise
    return held


@contextmanager
def place(user):
    """One of the few places at the picture maker, or Busy at once. Taken before the file is read out of Drive."""
    who = int(hashlib.sha256(str(user).encode()).hexdigest(), 16) % 512
    held = []

    def take(name):
        lock = _lock(name)
        if lock is not None:
            held.append(lock)
        return lock is not None
    try:
        if not take(f'who-{who}') or not any(take(number) for number in range(AT_ONCE)):
            raise Busy
        yield
    finally:
        for lock in reversed(held):
            os.close(lock)


def make(stream):
    """The JPEG of an open file, or b'' when it has none. Raises `Stopped`, or another error when the maker itself broke."""
    child = subprocess.Popen([sys.executable, '-I', _CHILD, str(SIDE), str(PIXELS), str(MEMORY_MB), str(CPU_SECONDS)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={'LANG': 'C.UTF-8'}, cwd=os.path.dirname(_CHILD),
                             close_fds=True)
    try:
        stream.seek(0)
        out, _ = child.communicate(stream.read(), timeout=SECONDS)
    except subprocess.TimeoutExpired:
        raise Stopped from None
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()
    if child.returncode < 0:        # killed for its time, or a decoder that fell over
        raise Stopped
    if child.returncode == 3:
        return b''
    if child.returncode or not out.startswith(b'\xff\xd8\xff') or len(out) > MOST:
        raise RuntimeError(f'the picture maker ended with {child.returncode}')
    return out


def _live():
    """The kept names of every content that still has a record somebody may open."""
    from erpnext_drive_integrations.file_links import mail_sending_rules as mails, request_rules as asks
    sums = set()
    for doctype, filters in ((service.DOCTYPE, {'state': rules.OPEN}), (mails.FILE, {'state': mails.READY}), (asks.KEPT, {'in_archive': 0})):
        sums.update(frappe.get_all(doctype, filters=filters, pluck='sha256', limit=0))
    return {os.path.basename(_path(one)) for one in sums if one}


def sweep():
    """Every day: pictures of a content whose last record is gone, and those nobody asked for in `card_picture_days`."""
    now, days = time.time(), service.settings()['card_picture_days']
    try:
        found = list(os.scandir(_folder()))
    except OSError:
        return
    live = _live() if found else set()
    for one in found:
        name, _, half = one.name.partition('.')
        try:
            age = now - one.stat().st_mtime
            if age > (LATE_SECONDS if half else days * 86400) or not half and name not in live:
                os.unlink(one.path)
        except FileNotFoundError:
            pass
        except OSError as error:
            quiet.log('File cards: a picture could not be deleted', error)
