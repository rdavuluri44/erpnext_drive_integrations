#!/usr/bin/env python3
"""ONLYOFFICE's spreadsheet script (sdkjs/cell) built from its public source at the tag of the image we pin (P61).

    build_cell.py build SDKJS OUT [PATCH ...]   on a build machine; SDKJS is a clean checkout of the tag, the patches are applied in this order
    build_cell.py same OUT OWN                  is OUT, built without a patch, the image's own file, byte for byte?
    build_cell.py put OUT                       inside the container, before the start: takes the two files into use

The compiler and its settings are those of ONLYOFFICE's last public build that had one (build/Gruntfile.js and package.json, v9.3): with them the
unchanged source gives the image's own two files, byte for byte (31 December 2026). ONLYOFFICE's code is AGPL v3.
"""
import gzip
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

VERSION, NUMBER = '10.0.0', '169'
ROOT = Path('/var/www/onlyoffice/documentserver')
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
    subprocess.run(['java', '-Xmx10g', '-jar', os.environ['COMPILER_JAR'], *args, f'--chunk_output_path_prefix={out}/'], cwd=sdkjs, check=True)
    last = out / 'sdk-all.js'
    last.write_bytes(last.read_bytes().rstrip(b'\n'))          # theirs ends without a line break


def build(sdkjs, out, *patches):
    sdkjs, out = Path(sdkjs).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for patch in patches:
        subprocess.run(['git', 'apply', '--whitespace=nowarn', str(Path(patch).resolve())], cwd=sdkjs, check=True)
    header = (sdkjs / 'build/license.header').read_text(encoding='utf-8')
    for mark, value in {'@@AppCopyright': 'Copyright (C) Ascensio System SIA 2009-2026. All rights reserved', '@@PublisherUrl': 'https://www.onlyoffice.com/',
                        '@@Version': VERSION, '@@Build': NUMBER}.items():
        header = header.replace(mark, value)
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


def put(built):
    """Both files belong together (a name in one is used in the other); the server's cache and the browsers' packed copies are made anew."""
    folder = ROOT / 'sdkjs/cell'
    for suffix in ('.bin', '.cache'):
        (folder / 'sdk-all').with_suffix(suffix).unlink(missing_ok=True)
    for name in NAMES:
        data, target = (Path(built) / name).read_bytes(), folder / name
        for path, body in ((target, data), (folder / (name + '.gz'), gzip.compress(data, compresslevel=9))):
            new = path.with_name(path.name + '.new')
            new.write_bytes(body)
            new.chmod(0o444)
            os.replace(new, path)
    return subprocess.run([str(ROOT / 'server/FileConverter/bin/x2t'), '-create-js-cache']).returncode


if __name__ == '__main__':
    assert len(sys.argv) > 2, __doc__
    sys.exit({'build': build, 'same': same, 'put': put}[sys.argv[1]](*sys.argv[2:]))
