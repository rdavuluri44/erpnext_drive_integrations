#!/usr/bin/env python3
"""ONLYOFFICE's spreadsheet script (sdkjs/cell) built from its public source at the tag of the image we pin (P61).

    build_cell.py build SDKJS OUT [PATCH ...]   on a build machine; SDKJS is a clean checkout of the tag, the patches are applied in this order
    build_cell.py same OUT OWN                  is OUT, built without a patch, the image's own file, byte for byte?
    build_cell.py pack OUT OWN KIT [PATCH ...]  the folder a site gets (../editor): both files packed, and their record
    build_cell.py proves OUT OWN KIT [PATCH ...]  are the files kept there what source and patches give today?

The compiler and its settings are those of ONLYOFFICE's last public build that had one (build/Gruntfile.js and package.json, v9.3): with them the
unchanged source gives the image's own two files, byte for byte (31 December 2026). ONLYOFFICE's code is AGPL v3.
"""
import hashlib
import json
import lzma
import os
import subprocess
import sys
from pathlib import Path

LOCK = json.loads((Path(__file__).resolve().parent / 'lock.json').read_text(encoding='utf-8'))     # source and compiler, pinned
IMAGE = json.loads((Path(__file__).resolve().parents[1] / 'filter-view-check.json').read_text(encoding='utf-8'))['image']      # the editor image we pin
VERSION, NUMBER, COMPILER = LOCK['version'], LOCK['build'], LOCK['compiler']
NAMES = ('sdk-all-min.js', 'sdk-all.js')


def compiled(sdkjs, out, header):
    config = json.loads((sdkjs / 'configs/cell.json').read_text(encoding='utf-8'))['sdk']
    externs = json.loads((sdkjs / 'configs/externs.json').read_text(encoding='utf-8'))['externs']
    said = {'CompanyName': 'ONLYOFFICE', 'ProductVersion': VERSION, 'BuildNumber': NUMBER, 'IsBeta': 'false'}
    small, large = config['min'], config['common']
    args = ['--externs=' + name for name in externs]
    args += [f"--define=window.AscCommon.g_c{name}='{value}'" for name, value in said.items()]
    args += ['--rewrite_polyfills=true', '--warning_level=QUIET', '--language_out=ECMASCRIPT5', '--compilation_level=ADVANCED']
    args += ['--js=' + name for name in small] + [f'--chunk=sdk-all-min:{len(small)}', f'--chunk_wrapper=sdk-all-min:{header}\n%s']
    args += ['--js=' + name for name in large] + [f'--chunk=sdk-all:{len(large)}:sdk-all-min',
                                                  f'--chunk_wrapper=sdk-all:{header}\n(function(window, undefined) {{%s\n}})(window);']
    jar = Path(os.environ['COMPILER_JAR'])
    assert hashlib.sha256(jar.read_bytes()).hexdigest() == COMPILER['jar_sha256'], 'another compiler: the names, and so the bytes, would differ'
    subprocess.run(['java', '-Xmx10g', '-jar', str(jar), *args, f'--chunk_output_path_prefix={out}/'], cwd=sdkjs, check=True)
    last = out / 'sdk-all.js'
    last.write_bytes(last.read_bytes().rstrip(b'\n'))          # theirs ends without a line break


def build(sdkjs, out, *patches):
    sdkjs, out = Path(sdkjs).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=sdkjs, check=True, capture_output=True, text=True).stdout.strip()
    assert head == LOCK['source']['commit'], 'not the source we pin'
    for patch in patches:
        subprocess.run(['git', 'apply', '--whitespace=nowarn', str(Path(patch).resolve())], cwd=sdkjs, check=True)
    header = (sdkjs / 'build/license.header').read_text(encoding='utf-8')
    for mark, value in {'@@AppCopyright': 'Copyright (C) Ascensio System SIA 2009-2026. All rights reserved', '@@PublisherUrl': 'https://www.onlyoffice.com/',
                        '@@Version': VERSION, '@@Build': NUMBER}.items():
        header = header.replace(mark, value)
    if patches:                                  # AGPL v3: a changed copy says so, and when
        header = header.replace(' */', ' *\n * Changed: ' + ', '.join(Path(p).stem for p in patches) + ' (' + LOCK['changed'] + ')\n * The changes: integrations/onlyoffice/source, github.com/rdavuluri44/erpnext_drive_integrations\n */')
    compiled(sdkjs, out, header)


def same(out, own):
    """The heading counts too. It holds a year, that of the build."""
    wrong = 0
    for name in NAMES:
        ours, theirs = ((Path(folder) / name).read_bytes() for folder in (out, own))
        for data, who in ((ours, 'built'), (theirs, 'image')):
            print(name, who, len(data), hashlib.sha256(data).hexdigest())
        if ours != theirs:
            wrong = 1
            at = next((i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b), min(len(ours), len(theirs)))
            print('  NOT the same, from byte', at, ours[max(0, at - 60):at + 60], '|', theirs[max(0, at - 60):at + 60], '| ends', ours[-30:], theirs[-30:])
    return wrong


def checksums(folder, names=NAMES):
    return {name: hashlib.sha256((Path(folder) / name).read_bytes()).hexdigest() for name in names}


def recipe(patches):
    """What the built files are made from."""
    return {'version': f'{VERSION} (build:{NUMBER})', 'docker_image': IMAGE, 'source': LOCK['source'], 'compiler': {name: COMPILER[name] for name in ('name', 'version', 'jar_sha256')},
            'patches': {Path(p).name: hashlib.sha256(Path(p).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for p in patches}}


def pack(out, own, kit, *patches):
    """The folder a site gets: the two files packed, and what they are. Only for a version meant for a site; trials pack their own."""
    kit = Path(kit)
    for name in NAMES:
        (kit / (name + '.xz')).write_bytes(lzma.compress((Path(out) / name).read_bytes(), preset=9 | lzma.PRESET_EXTREME))
    record = {**recipe(patches), 'ours': checksums(out), 'image': checksums(own)}
    (kit / 'build.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8', newline='\n')
    print({name: (kit / (name + '.xz')).stat().st_size for name in NAMES})


def proves(out, own, kit, *patches):
    """Are the files kept for the sites what source and patches give today, byte for byte?"""
    record = json.loads((Path(kit) / 'build.json').read_text(encoding='utf-8'))
    wrong = [what for what, now in {**recipe(patches), 'ours': checksums(out), 'image': checksums(own)}.items() if record.get(what) != now]
    wrong += [name + '.xz' for name in NAMES if lzma.decompress((Path(kit) / (name + '.xz')).read_bytes()) != (Path(out) / name).read_bytes()]
    print('the kept files are NOT what source and patches give: ' + ', '.join(wrong) if wrong else 'the kept files are what source and patches give, byte for byte')
    return 1 if wrong else 0


if __name__ == '__main__':
    assert len(sys.argv) > 2, __doc__
    sys.exit({'build': build, 'same': same, 'pack': pack, 'proves': proves}[sys.argv[1]](*sys.argv[2:]))
