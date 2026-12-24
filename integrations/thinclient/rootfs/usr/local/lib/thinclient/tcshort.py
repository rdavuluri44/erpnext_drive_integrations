#!/usr/bin/python3
"""Short version numbers of the thin client (P296 follow-up; owner, 20 December 2026: the start menu's lines agreed
with short numbers, "the one menus change we saved for next build. include that as well").

Every published update gets the next short number, v1.N, N counting the published updates. The list of them is
versions.txt (integrations/thinclient/versions.txt in the repository, /usr/local/lib/thinclient/versions.txt in the
image): one line per published update, "<build ID> v1.N", in the order they were published. The release step adds
the line (tcshort.py add <build ID>) before it signs the update's list, so the signed list (latest.json, "short") and
a release stick (short-version beside version) carry the number; the line is committed with the release record. A
build that is not in the list is a test build and shows "v1.N test", N the last number plus one. The long build ID
(for example 20261220-ff8daed) stays in the support report only.

Where a slot's short number comes from, first that applies:
  1. the slot's signed list (latest.json) when it is for the slot's version and carries "short";
  2. the running image's versions.txt (every update published before this image was built);
  3. the slot's short-version file (written by build_stick.sh and build_desktop.sh from the list at build time);
  4. for the version that is running here only: "v1.N test", N the list's last number plus one;
  else nothing, and the menu shows the line without a number.

  tcshort.py show BUILD_ID [--list FILE]   prints the short number a build gets (v1.N, or v1.N test)
  tcshort.py add BUILD_ID [--list FILE]    the release step: adds BUILD_ID as the next published update

Written with AI assistance (Claude Code).
"""
import json
import os
import re
import sys
from pathlib import Path

INSTALLED = '/usr/local/lib/thinclient/versions.txt'
_HERE = Path(__file__).resolve().parents
# integrations/thinclient/versions.txt (this file is integrations/thinclient/rootfs/usr/local/lib/thinclient/tcshort.py;
# in the image, /usr/local/lib/thinclient/, it reads INSTALLED instead)
REPOSITORY = (_HERE[5] if len(_HERE) > 5 else _HERE[0]) / 'versions.txt'
FILE = 'short-version'          # beside "version" in a slot (a stick made by build_stick.sh, a desktop bundle)
KEY = 'short'                   # in the signed list (latest.json), written by stick_manifest.py
MAJOR = 'v1'
TEST = ' test'
BUILD = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
SHORT = re.compile(r'^v1\.[1-9][0-9]{0,4}( test)?$')
LINE = re.compile(r'^(?P<build>\S+)\s+v1\.(?P<n>[1-9][0-9]{0,4})$')


class ListError(ValueError):
    """versions.txt is not as the release step writes it."""


def default_list():
    return os.environ.get('THINCLIENT_VERSIONS') or (INSTALLED if os.path.isfile(INSTALLED) else str(REPOSITORY))


def parse(text):
    """[(build ID, 'v1.N')] in order; every number the one before plus one, from v1.1, each build ID once."""
    out, seen = [], set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        match = LINE.match(line)
        if not match or not BUILD.match(match['build']):
            raise ListError(f'line {number}: "<build ID> v1.N" expected')
        if int(match['n']) != len(out) + 1:
            raise ListError(f'line {number}: v1.{len(out) + 1} expected, not v1.{match["n"]}')
        if match['build'] in seen:
            raise ListError(f'line {number}: {match["build"]} is listed twice')
        seen.add(match['build'])
        out.append((match['build'], f'{MAJOR}.{match["n"]}'))
    return out


def load(path=None):
    """The list, or [] when it cannot be read (the menu then shows no numbers it cannot be sure of)."""
    try:
        with open(path or default_list(), encoding='utf-8') as handle:
            return parse(handle.read())
    except (OSError, ListError, UnicodeDecodeError):
        return []


def listed(build, table):
    return next((short for b, short in table if b == build), '')


def next_test(table):
    return f'{MAJOR}.{len(table) + 1}{TEST}'


def for_build(build, table):
    """What a build gets when it is made or signed: its number when published, else "v1.N test"."""
    return listed(build, table) or next_test(table)


def valid(text):
    return text if isinstance(text, str) and SHORT.match(text) else ''


def _read(path, size=4096):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read(size)
    except OSError:
        return ''


def from_signed_list(folder, version):
    try:
        info = json.loads(_read(os.path.join(folder, 'latest.json'), 65536) or 'null')
    except ValueError:
        return ''
    if not isinstance(info, dict) or not version or info.get('version') != version:
        return ''
    return valid(info.get(KEY))


def of_folder(folder, version, table, own=False):
    """A slot's short number (the order in the module's description); '' when it cannot be told."""
    if not version:
        return ''
    return (from_signed_list(folder, version) or listed(version, table)
            or valid(_read(os.path.join(folder, FILE), 64).strip()) or (next_test(table) if own else ''))


DESKTOP_DIRS = {'A': 'live', 'B': 'live-b'}    # a desktop's slot folders on TC_DATA (as thinclient-menu)
KERNEL_KEY = 'tc_short'                        # a desk VM's kernel line: its host's short number (tchost.desk_cmdline)


def kernel_form(short):
    """A short number as a word on a kernel line ("v1.13", "v1.14-test"); '' when it is not one."""
    return valid(short).replace(TEST, '-test')


def running(line=None, medium='/run/live/medium'):
    """The short number of what runs here (20 December 2026, the Desk page's user menu, tc_version): in a desk VM the
    host's (tc_short= on the desk's kernel line); else the running slot's, as the start menu shows it (of_folder with
    own=True: "v1.N", or "v1.N test" for a build not published). '' when it cannot be told."""
    if line is None:
        line = _read('/proc/cmdline', 65536)
    words = dict(w.split('=', 1) for w in line.split() if '=' in w)
    if KERNEL_KEY in words:
        return valid(words[KERNEL_KEY].replace('-test', TEST))
    folder = medium
    if words.get('tc_route') == 'desktop':
        folder = os.path.join(medium, DESKTOP_DIRS.get(words.get('tc_slot') or 'A', 'live'))
    version = _read(os.path.join(folder, 'version'), 128).strip()
    return of_folder(folder, version, load(), own=True) if BUILD.match(version) else ''


def suffix(text, short):
    """The agreed way a number is shown: "<text> (v1.11)"; the text alone when the number is not known."""
    return f'{text} ({short})' if short else text


def add(build, path):
    """The release step: BUILD as the next published update (refused when it is listed already)."""
    if not BUILD.match(build):
        raise ListError(f'{build!r} is not a build ID')
    with open(path, encoding='utf-8') as handle:
        text = handle.read()
    table = parse(text)
    if listed(build, table):
        raise ListError(f'{build} is listed already as {listed(build, table)}')
    short = f'{MAJOR}.{len(table) + 1}'
    with open(path, 'a', encoding='utf-8', newline='\n') as handle:
        handle.write(('' if not text or text.endswith('\n') else '\n') + f'{build} {short}\n')
    return short


def main(argv):
    args = list(argv[1:])
    path = None
    if '--list' in args:
        at = args.index('--list')
        path = args[at + 1] if at + 1 < len(args) else ''
        del args[at:at + 2]
    if len(args) != 2 or args[0] not in ('show', 'add') or not path and path is not None:
        print(__doc__.split('\n\n')[0], file=sys.stderr)
        print('usage: tcshort.py show|add BUILD_ID [--list FILE]', file=sys.stderr)
        return 64
    path = path or default_list()
    try:
        if args[0] == 'add':
            print(add(args[1], path))
            return 0
        with open(path, encoding='utf-8') as handle:
            print(for_build(args[1], parse(handle.read())))
        return 0
    except (OSError, ListError) as exc:
        print(f'tcshort: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
