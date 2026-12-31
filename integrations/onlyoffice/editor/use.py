#!/usr/bin/env python3
"""Takes our build of ONLYOFFICE's spreadsheet script and our copies of a few files of its start into use, wholly or not at all (P61). Runs in the editor's
container before each start.

    use.py            exit 0: the editor may start, with our files or, for any other image, with the image's own. Anything else: it must not start
    use.py --check    writes nothing; says as a list what the running editor lacks: [] when it is ours
    use.py --which    writes nothing; says which build runs: ours, the image's own, or neither

Started with python3 -I, so that nothing in this folder is taken for a part of Python; a file that does not belong here is refused all the same.

This folder holds the two built files, packed, and build.json with their checksums and those of the image's own files. The two belong together (names
of one are used in the other), and the server must run the same script as the browsers, so its compiled copy and the packed copies for the web server
go with them. A stop half-way is put right at the next start: the image's own files are kept beside ours until the container is made anew.
Only the spreadsheet editor's script is changed. How the files are made: ../source/build_cell.py.

The folder start holds the files of the editors' start page (web-apps) that build on a part and do not name it, with that part named (register OFFICE-37),
and files.json with the checksums. All of them or none; they and the script do not need each other. How they are made: ../source/start_files.py.
"""
import gzip
import hashlib
import json
import lzma
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('ONLYOFFICE_ROOT', '/var/www/onlyoffice/documentserver'))
NAMES = ('sdk-all-min.js', 'sdk-all.js')
CACHES = ('sdk-all.bin', 'sdk-all.cache')
BELONGS = {'use.py', 'build.json', 'start', '__pycache__', *(name + '.xz' for name in NAMES)}
MODE = 0o444                         # as the image's own files
DONE = 'sdk-all.in-use.json'         # written last: the checksums of everything put there


def folder():
    return ROOT / 'sdkjs/cell'


def checksum(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def state(record):
    """'ours', 'image' or 'neither'. Both files count, and what the browsers get."""
    for name in NAMES:
        packed = folder() / (name + '.gz')
        try:
            if packed.exists() and hashlib.sha256(gzip.decompress(packed.read_bytes())).hexdigest() != checksum(folder() / name):
                return 'neither'
        except (OSError, EOFError):
            return 'neither'
    for which in ('ours', 'image'):
        if all(checksum(folder() / name) == record[which][name] for name in NAMES):
            return which
    return 'neither'


def write(path, data):
    """The whole file or the old one, also when the power goes."""
    new = path.with_name(path.name + '.new')
    with open(new, 'wb') as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    new.chmod(MODE)
    os.replace(new, path)


def place(files):
    """Both files, the browsers' copies and the server's compiled copy. The old compiled copy goes first: without one the server reads the script."""
    (folder() / DONE).unlink(missing_ok=True)
    for name in CACHES:
        (folder() / name).unlink(missing_ok=True)
    for name, data in files.items():
        write(folder() / name, data)
        write(folder() / (name + '.gz'), gzip.compress(data, compresslevel=9))
    try:
        failed = subprocess.run([str(ROOT / 'server/FileConverter/bin/x2t'), '-create-js-cache']).returncode
    except OSError as error:
        failed = error
    if failed:
        for name in CACHES:
            (folder() / name).unlink(missing_ok=True)
        print('editor script: the server has no compiled copy and reads the script at each save', file=sys.stderr)
    write(folder() / DONE, json.dumps(placed()).encode())


def placed():
    return {name: checksum(folder() / name) for name in (*NAMES, *(name + '.gz' for name in NAMES), *CACHES)}


def settled():
    """Everything is as it was left at the end of `place`, the server's compiled copy too."""
    try:
        return json.loads((folder() / DONE).read_text()) == placed()
    except (OSError, ValueError):
        return False


def kept(record):
    """The image's own two files: in place, or kept beside ours."""
    found = {}
    for name in NAMES:
        for path in (folder() / name, folder() / (name + '.image')):
            if checksum(path) == record['image'][name]:
                found[name] = path.read_bytes()
                break
    return found if len(found) == len(NAMES) else None


def unpacked(record):
    files = {}
    for name in NAMES:
        try:
            files[name] = lzma.decompress((HERE / (name + '.xz')).read_bytes())
        except (OSError, lzma.LZMAError, EOFError):
            return None
        if hashlib.sha256(files[name]).hexdigest() != record['ours'][name]:
            return None
    return files


def web():
    return ROOT / 'web-apps/apps'


def start_files():
    """The files of the start and their checksums; none when this folder comes without them (a trial's)."""
    try:
        return json.loads((HERE / 'start/files.json').read_text(encoding='utf-8'))['files']
    except FileNotFoundError:
        return {}


def packed_right(path):
    """The web server gives the packed copy when there is one: it holds the same."""
    packed = path.with_name(path.name + '.gz')
    try:
        return not packed.exists() or hashlib.sha256(gzip.decompress(packed.read_bytes())).hexdigest() == checksum(path)
    except (OSError, EOFError):
        return False


def start_state(files):
    """'ours', 'image' or 'neither', of all the files together and of what the browsers get."""
    if all(packed_right(web() / name) for name in files):
        for which in ('ours', 'image'):
            if all(checksum(web() / name) == sums[which] for name, sums in files.items()):
                return which
    return 'neither'


def start_kept(files):
    """The image's own files: in place, or kept beside ours."""
    found = {}
    for name, sums in files.items():
        for path in (web() / name, web() / (name + '.image')):
            if checksum(path) == sums['image']:
                found[name] = path.read_bytes()
                break
    return found if len(found) == len(files) else None


def use_start():
    """Our copies of the start's files, or all of the image's own. A stop half-way is put right at the next start."""
    files = start_files()
    now = start_state(files) if files else 'ours'
    if now == 'ours':
        print('editor start: our files, already in use' if files else 'editor start: this folder has none of our files for it', file=sys.stdout if files else sys.stderr)
        return 0
    own = start_kept(files)
    if own is None:
        if any((web() / (name + '.image')).exists() for name in files):
            print('editor start: the files are neither ours nor the image\'s, and the image\'s own are lost. Make the container anew', file=sys.stderr)
            return 1
        print('editor start: another editor image; nothing is changed, OUR REPAIR OF THE START IS NOT IN IT', file=sys.stderr)
        return 0
    ours = {name: (HERE / 'start' / name).read_bytes() for name, sums in files.items() if checksum(HERE / 'start' / name) == sums['ours']}
    if len(ours) != len(files):
        print('editor start: our files do not have their checksum; the image\'s own are used, OUR REPAIR OF THE START IS NOT IN IT', file=sys.stderr)
        if now == 'image':
            return 0
        ours = own
    for name, data in own.items():
        if checksum(web() / (name + '.image')) != files[name]['image']:
            write(web() / (name + '.image'), data)
    for name, data in ours.items():
        write(web() / name, data)
        if (web() / (name + '.gz')).exists():            # the image packs them after this step at its first start; from then on they are there
            write(web() / (name + '.gz'), gzip.compress(data, compresslevel=9))
    now = start_state(files)
    print('editor start:', {'ours': 'our files', 'image': "the image's own, OUR REPAIR OF THE START IS NOT IN IT", 'neither': 'NOT whole, the editor must not start'}[now])
    return 1 if now == 'neither' else 0


def use():
    if strange := sorted(p.name for p in HERE.iterdir() if p.name not in BELONGS):
        print('editor script: files that do not belong in ' + str(HERE) + ': ' + ', '.join(strange) + '. Render the editor stack again', file=sys.stderr)
        return 1
    record = json.loads((HERE / 'build.json').read_text(encoding='utf-8'))
    now = state(record)
    if now == 'ours' and settled():
        print('editor script: our build, already in use')
        return 0
    own = kept(record)
    if own is None:
        if any((folder() / (name + '.image')).exists() for name in NAMES):
            print('editor script: the files are neither ours nor the image\'s, and the image\'s own are lost. Make the container anew', file=sys.stderr)
            return 1
        print('editor script: another editor image; nothing is changed, OUR REPAIRS ARE NOT IN IT', file=sys.stderr)
        return 0
    ours = unpacked(record)
    if ours is None and now == 'image':
        print('editor script: our files do not have their checksum; the image\'s own are used, OUR REPAIRS ARE NOT IN IT', file=sys.stderr)
        return 0
    for name, data in own.items():
        if checksum(folder() / (name + '.image')) != record['image'][name]:
            write(folder() / (name + '.image'), data)
    place(ours or own)
    now = state(record)
    print('editor script:', {'ours': 'our build', 'image': "the image's own, OUR REPAIRS ARE NOT IN IT", 'neither': 'NOT whole, the editor must not start'}[now])
    return 1 if now == 'neither' else 0


def which():
    record = json.loads((HERE / 'build.json').read_text(encoding='utf-8'))
    now = state(record)
    files = start_files()
    said = ' '.join(f'{name}={(checksum(folder() / name) or "none")[:12]}' for name in NAMES)
    return now, f'{now} {said} start={start_state(files) if files else "none"}'


def main(asked):
    if asked == ['--check']:
        now, said = which()
        lacks = [] if now == 'ours' else ['all of them: ' + {'image': "the image's own script runs"}.get(now, 'an unknown script runs') + f' ({said})']
        files = start_files()
        if files and (start := start_state(files)) != 'ours':
            lacks.append('the start: ' + {'image': "the image's own files run"}.get(start, 'unknown files run') + ' (OFFICE-37)')
        print(json.dumps(lacks))
        return 0
    if asked == ['--which']:
        print(which()[1])
        return 0
    return use() or use_start()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
