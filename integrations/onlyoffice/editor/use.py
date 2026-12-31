#!/usr/bin/env python3
"""Takes our build of ONLYOFFICE's spreadsheet script into use, wholly or not at all (P61). Runs in the editor's container before each start.

    use.py            exit 0: the editor may start, with our two files or, for any other image, with the image's own two. Anything else: it must not start
    use.py --check    writes nothing; says as a list what the running editor lacks: [] when it is ours
    use.py --which    writes nothing; says which build runs: ours, the image's own, or neither

Started with python3 -I, so that nothing in this folder is taken for a part of Python; a file that does not belong here is refused all the same.

This folder holds the two built files, packed, and build.json with their checksums and those of the image's own files. The two belong together (names
of one are used in the other), and the server must run the same script as the browsers, so its compiled copy and the packed copies for the web server
go with them. A stop half-way is put right at the next start: the image's own files are kept beside ours until the container is made anew.
Only the spreadsheet editor is changed. How the files are made: ../source/build_cell.py.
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
BELONGS = {'use.py', 'build.json', '__pycache__', *(name + '.xz' for name in NAMES)}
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
    return now, now + ' ' + ' '.join(f'{name}={(checksum(folder() / name) or "none")[:12]}' for name in NAMES)


def main(asked):
    if asked == ['--check']:
        now, said = which()
        print(json.dumps([] if now == 'ours' else ['all of them: ' + {'image': "the image's own script runs"}.get(now, 'an unknown script runs') + f' ({said})']))
        return 0
    if asked == ['--which']:
        print(which()[1])
        return 0
    return use()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
