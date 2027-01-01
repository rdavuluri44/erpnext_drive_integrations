"""The person's colour and mode for the Web window (P198; owner, 27 December 2026: six colour themes, chosen by each
person; 28 December 2026: "i need the same look in both places. so get it here on tc").

The way: the Desk's own page -> the consent extension (desk-look.js) -> thinclient-consent-host ("tc-look") ->
thinclient-web-ctl (the request "look", kept in memory only, and only while a Work session is open) -> look.json in the Web browser's runtime folder (in the
session's memory, wiped with it) -> thinclient-web-bt-host ("look") -> the Web extension, whose pages put the name in
<html data-colour> and the mode in <html data-theme>; web-extension/colours.css holds the values.

Only a name and light or dark travel, never a value. A name is a short word of small letters; which names exist is the
pages' own list (an unknown one gives the default there). thinclient-web-ctl forgets the look at the Desk's sign-out
("end") and at every kiosk start or wipe, drops a look that was on its way then, and never writes one into a Web session
of another Work session, so before the sign-in and after the sign-out the default counts; its own idle
end of the Web window keeps it, because the person is still signed in.

28 December 2026 (P198, Alt+Space and Alt+Home in the Web window): desk.json in the same folder says whether the
Desk's page takes the keys of 28 December ({"keys": true}: its hello named "keys-1228"); thinclient-web-ctl writes it
when the Desk says so and when a Web session is made, and thinclient-web-bt-host gives it with the look ("keys"), so
the Web extension's keys.js stops those two keys from reaching a site only when the Desk will act on them. Gone
with the session; false until the Desk says so.
1 January 2027 (tcfrozen.py): with it, "taken": true while the Desk's page answers key-taken (thinclient-web-ctl
writes it at each change), so keys.js takes Ctrl+Shift+` in the Browser only then. Left out when false. Written with
AI assistance (Claude).
"""
import json
import os
import re
import secrets
import stat

LOOK_FILE = 'look.json'
DESK_FILE = 'desk.json'      # 28 December 2026: whether the Desk takes the keys of 28 December
NAME = re.compile(r'^[a-z]{1,20}$')
FILE_MAX = 256


def clean(colour, dark):
    """{'colour', 'dark'} when both have the agreed shape, else None."""
    if not isinstance(colour, str) or not NAME.match(colour) or not isinstance(dark, bool):
        return None
    return {'colour': colour, 'dark': dark}


def write(folder, look, owner=None):
    """thinclient-web-ctl: the look into the runtime folder (a new file moved in place, never over a link); None removes
    it. `owner` (uid, gid): the Web user reads it."""
    path = os.path.join(folder, LOOK_FILE)
    if look is None:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    _put(path, {'colour': look['colour'], 'dark': look['dark']}, owner)


def write_desk(folder, keys, owner=None, taken=False):
    """28 December 2026: thinclient-web-ctl: whether the Desk takes the keys of 28 December, into the runtime folder;
    1 January 2027: and whether it answers key-taken ("taken", only when true)."""
    data = {'keys': keys is True}
    if taken is True:
        data['taken'] = True
    _put(os.path.join(folder, DESK_FILE), data, owner)


def _put(path, data, owner):
    """A new file moved in place, never over a link; `owner` (uid, gid): the Web user reads it."""
    tmp = f'{path}.{secrets.token_hex(6)}.new'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o644)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
            if owner is not None and hasattr(os, 'fchown'):
                os.fchown(handle.fileno(), owner[0], owner[1])
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read(folder):
    """thinclient-web-bt-host: the look, or None (none written, not ours, or not of the agreed shape)."""
    got = _get(folder, LOOK_FILE)
    return clean(got.get('colour'), got.get('dark')) if isinstance(got, dict) else None


def read_desk(folder):
    """28 December 2026: thinclient-web-bt-host: True only when desk.json says the Desk takes the keys of 28
    December."""
    got = _get(folder, DESK_FILE)
    return isinstance(got, dict) and got.get('keys') is True


def read_desk_taken(folder):
    """1 January 2027: thinclient-web-bt-host: True only when desk.json says the Desk answers key-taken."""
    got = _get(folder, DESK_FILE)
    return isinstance(got, dict) and got.get('taken') is True


def _get(folder, name):
    """The file's JSON, or None (none written, not a plain file, too long, or not JSON)."""
    if not folder:
        return None
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        fd = os.open(os.path.join(folder, name), flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        data = os.read(fd, FILE_MAX + 1) if stat.S_ISREG(info.st_mode) and info.st_size <= FILE_MAX else b''
    finally:
        os.close(fd)
    try:
        return json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        return None
