#!/usr/bin/env python3
"""ONLYOFFICE's spreadsheet script (sdkjs/cell) built from its public source at the tag of the image we pin (P61).

    build_cell.py build SDKJS OUT [joined|small|compiled]   on a build machine; SDKJS is a checkout of the tag
    build_cell.py put BUILT                                 inside the container, before the start: takes the two files into use

joined: ONLYOFFICE's own build/build.py, which only joins files. small: the same made smaller by esbuild, no name of a property changed.
compiled: with the compiler and settings of their last public build that had one (Gruntfile.js, v9.3). ONLYOFFICE's code is AGPL v3.
"""
import gzip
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
    said = {'CompanyName': 'onlyoffice', 'ProductVersion': VERSION, 'BuildNumber': NUMBER, 'IsBeta': 'false'}
    small, large = config['min'], config['common']
    args = ['--externs=' + name for name in externs]
    args += [f"--define=window.AscCommon.g_c{name}='{value}'" for name, value in said.items()]
    args += ['--rewrite_polyfills=true', '--warning_level=QUIET', '--language_out=ECMASCRIPT5', '--compilation_level=ADVANCED']
    args += ['--js=' + name for name in small] + [f'--chunk=sdk-all-min:{len(small)}', f'--chunk_wrapper=sdk-all-min:{header}\n%s']
    args += ['--js=' + name for name in large] + [f'--chunk=sdk-all:{len(large)}:sdk-all-min',
                                                  f'--chunk_wrapper=sdk-all:{header}\n(function(window, undefined) {{%s}})(window);']
    subprocess.run(['java', '-Xmx10g', '-jar', os.environ['COMPILER_JAR'], *args, f'--chunk_output_path_prefix={out}/'], cwd=sdkjs, check=True)


def build(sdkjs, out, way='joined'):
    sdkjs, out = Path(sdkjs).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, 'build/build.py', '--product', 'cell'], cwd=sdkjs, check=True,
                   env={**os.environ, 'PRODUCT_VERSION': VERSION, 'BUILD_NUMBER': NUMBER})
    header = (sdkjs / 'deploy/sdkjs/cell/sdk-all.js').read_text(encoding='utf-8').split('*/')[0] + '*/'
    if way == 'compiled':
        return compiled(sdkjs, out, header)
    for name in NAMES:
        text = (sdkjs / 'deploy/sdkjs/cell' / name).read_text(encoding='utf-8')
        if way == 'small':
            made = subprocess.run([os.environ['ESBUILD'], '--minify', '--legal-comments=none', '--charset=utf8', '--log-level=error', '--loader=js'],
                                  input=text.encode(), stdout=subprocess.PIPE, check=True).stdout.decode()
            text = header + '\n' + made
        (out / name).write_text(text, encoding='utf-8', newline='\n')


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
    sys.exit({'build': build, 'put': put}[sys.argv[1]](*sys.argv[2:]))
