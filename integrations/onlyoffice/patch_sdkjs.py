#!/usr/bin/env python3
"""Correct two faults in ONLYOFFICE's spreadsheet code at container start (P61, register OFFICE-8).

`Filters.Read_FromBinary2` (cell/model/WorkbookElems.js) stores the *return value* of
`AutoFilterDateElem.Read_FromBinary2`, which returns nothing. A date filter read back from the editor's own change
records therefore becomes an empty entry, and writing it again throws "reading 'xh'" of undefined: the server cannot
save the file. The correction reads first and stores the element.

`AutoFilterDateElem` writes its start and end (an Excel date: whole days plus the time of day as a fraction) as
whole numbers, so a date filter by hour, minute or second loses its time in the copy inside a sheet view. The
second correction writes and reads both as full numbers. It changes the change record, so the server and every
browser must run the same script: both load this file, and a restart gives browsers a new cache address.

Runs inside the editor container before it starts. Each correction applies only when the built file holds its faulty
code exactly once; otherwise that correction is left out and the script says so. The compiled script cache is rebuilt afterwards, because
the server would otherwise keep running the old code.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('ONLYOFFICE_ROOT', '/var/www/onlyoffice/documentserver'))
FAULT = re.compile(r'var (\w+)=new (\w+);this\.(\w+)\.push\(\1\.Eh\((\w+)\)\)')
FIXED = re.compile(r'var (\w+)=new (\w+);\1\.Eh\((\w+)\);this\.(\w+)\.push\(\1\)')


TIMES_FAULT = re.compile(r'(\w+)\.prototype\.xh=function\((\w)\)\{\2\.Ya\(this\.start\);\2\.Ya\(this\.end\);\2\.Ya\(this\.(\w+)\)\};'
                         r'\1\.prototype\.Eh=function\((\w)\)\{this\.start=\4\.fb\(\);this\.end=\4\.fb\(\);this\.\3=\4\.fb\(\)\}')
TIMES_NEW = r'\1.prototype.xh=function(\2){\2.Yw(this.start);\2.Yw(this.end);\2.Ya(this.\3)};\1.prototype.Eh=function(\4){this.start=\4.Fw();this.end=\4.Fw();this.\3=\4.fb()}'
TIMES_FIXED = re.compile(r'\.Yw\(this\.start\);\w\.Yw\(this\.end\);\w\.Ya\(this\.\w+\)\}')


def correct_one(text, fault, replacement, fixed):
    if len(fault.findall(text)) == 1:
        return fault.sub(replacement, text), 'patched'
    return text, 'already' if len(fixed.findall(text)) == 1 else 'unknown'


def corrected(text):
    """(new text, {correction: 'patched' | 'already' | 'unknown'})."""
    text, empty = correct_one(text, FAULT, r'var \1=new \2;\1.Eh(\4);this.\3.push(\1)', FIXED)
    text, times = correct_one(text, TIMES_FAULT, TIMES_NEW, TIMES_FIXED)
    return text, {'date-filter': empty, 'time-of-day': times}


def main():
    target = ROOT / 'sdkjs/cell/sdk-all.js'
    text = target.read_text(encoding='utf-8', errors='surrogateescape')
    new, states = corrected(text)
    if new != text:
        target.chmod(0o644)
        target.write_text(new, encoding='utf-8', errors='surrogateescape')
        target.chmod(0o444)
        for suffix in ('.bin', '.cache'):          # compiled from the old text
            target.with_suffix(suffix).unlink(missing_ok=True)
        if subprocess.run([str(ROOT / 'server/FileConverter/bin/x2t'), '-create-js-cache']).returncode:
            print('cloud-integrations: script cache not rebuilt; the server compiles at each save', file=sys.stderr)
    for name, state in states.items():
        if state == 'unknown':
            print(f'cloud-integrations: {name} correction NOT applied: this editor build is different '
                  '(register OFFICE-8)', file=sys.stderr)
        else:
            print(f'cloud-integrations: {name} correction {state}')
    return 1 if 'unknown' in states.values() else 0


if __name__ == '__main__':
    sys.exit(main())
