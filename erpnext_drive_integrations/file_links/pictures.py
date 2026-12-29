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
WAIT = 3                # seconds a client waits before it asks again
KINDS = frozenset(('pdf', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'tiff'))      # by the file's bytes (`kinds.family`)
_CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'picture_child.py')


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
        return None


def keep(sha256, found):
    _folder(make=True)
    path = _path(sha256)
    part = f'{path}.{os.getpid()}-{time.monotonic_ns()}'
    with open(part, 'xb') as stream:
        stream.write(found)
    os.replace(part, path)


@contextmanager
def place(user):
    """One of the few places at the picture maker, or Busy at once. Taken before the file is read out of Drive."""
    from frappe.utils.file_lock import LockTimeoutError
    from frappe.utils.synchronization import filelock
    who = int(hashlib.sha256(str(user).encode()).hexdigest(), 16) % 512
    held = []

    def take(name):
        lock = filelock(name, timeout=0)
        try:
            lock.__enter__()
        except LockTimeoutError:
            return False
        held.append(lock)
        return True
    try:
        if not take(f'card-picture-who-{who}') or not any(take(f'card-picture-{number}') for number in range(AT_ONCE)):
            raise Busy
        yield
    finally:
        for lock in reversed(held):
            lock.__exit__(None, None, None)


def make(stream):
    """The JPEG of an open file, or b'' when it has none. Raises when the maker itself broke."""
    child = subprocess.Popen([sys.executable, '-I', _CHILD, str(SIDE), str(PIXELS), str(MEMORY_MB), str(CPU_SECONDS)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={'LANG': 'C.UTF-8'}, cwd=os.path.dirname(_CHILD),
                             close_fds=True)
    try:
        stream.seek(0)
        out, _ = child.communicate(stream.read(), timeout=SECONDS)
    except subprocess.TimeoutExpired:
        out = b''
        return out
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate()
    if child.returncode in (3, -9, -24):        # nothing to show; killed for its time or memory
        return b''
    if child.returncode or not out.startswith(b'\xff\xd8\xff') or len(out) > MOST:
        raise RuntimeError(f'the picture maker ended with {child.returncode}')
    return out


def sweep():
    """Every day: pictures that nobody asked for in `card_picture_days` go."""
    oldest = time.time() - service.settings()['card_picture_days'] * 86400
    try:
        found = list(os.scandir(_folder()))
    except OSError:
        return
    for one in found:
        try:
            if one.stat().st_mtime < oldest:
                os.unlink(one.path)
        except OSError as error:
            quiet.log('File cards: a picture could not be deleted', error)
