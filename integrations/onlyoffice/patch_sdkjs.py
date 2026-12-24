#!/usr/bin/env python3
"""Corrections to ONLYOFFICE's built spreadsheet script, made at container start (P61, register OFFICE-8 and OFFICE-11).

`Filters.Read_FromBinary2` (cell/model/WorkbookElems.js) stores the *return value* of
`AutoFilterDateElem.Read_FromBinary2`, which returns nothing. A date filter read back from the editor's own change
records therefore becomes an empty entry, and writing it again throws "reading 'xh'" of undefined: the server cannot
save the file. The correction reads first and stores the element.

`AutoFilterDateElem` writes its start and end (an Excel date: whole days plus the time of day as a fraction) as
whole numbers, so a date filter by hour, minute or second loses its time in the copy inside a sheet view. The
second correction writes and reads both as full numbers. It changes the change record, so the server and every
browser must run the same script: both load this file, and a restart gives browsers a new cache address.

India dates, dd-mmm-yy (owner, 22 December 2026, register OFFICE-11). Two changes, for the en-IN region only:
- a date typed into a cell as numbers (22-12-26, 22/12/2026, 2026-12-22) gets the format dd-mmm-yy (22-Dec-26)
  instead of en-IN's short date dd-mm-yyyy. Only the format given after the typed text is read changes: the day and
  month order still comes from en-IN's short date (day first), and the short date itself (formula bar, built-in
  format 14, TODAY()) stays dd-mm-yyyy with four-digit years, so editing a date never turns 2045 into 1945;
- dd-mmm-yy is first in en-IN's own list of date formats (Format cells, Date).

Runs inside the editor container before it starts. Each correction applies only when the built file holds its
original code exactly once; otherwise that correction is left out, the script says so and the editor starts as it
is. The compiled script cache is rebuilt afterwards, because the server would otherwise keep running the old code,
and the compressed copy that the web server sends to browsers (`sdk-all.js.gz`) is written again whenever it no
longer matches the script.
"""
import gzip
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get('ONLYOFFICE_ROOT', '/var/www/onlyoffice/documentserver'))
FAULT = re.compile(r'var (\w+)=new (\w+);this\.(\w+)\.push\(\1\.Eh\((\w+)\)\)')
FIXED = re.compile(r'var (\w+)=new (\w+);\1\.Eh\((\w+)\);this\.(\w+)\.push\(\1\)')
# The corrected shape alone is ordinary code elsewhere in the file (15 times in 10.0.0 build 169), so an already
# corrected file matched FIXED 16 times and was reported as "NOT applied" at every restart (22 December 2026). The
# date filter element's own class is found by its reader (`this.start=…;this.end=…`, before or after the time-of-day
# correction), and only `new <that class>` read then stored counts.
DATE_ELEM = re.compile(r'(\w+)\.prototype\.Eh=function\((\w)\)\{this\.start=\2\.(?:fb|Fw)\(\);this\.end=\2\.(?:fb|Fw)\(\)')


TIMES_FAULT = re.compile(r'(\w+)\.prototype\.xh=function\((\w)\)\{\2\.Ya\(this\.start\);\2\.Ya\(this\.end\);\2\.Ya\(this\.(\w+)\)\};'
                         r'\1\.prototype\.Eh=function\((\w)\)\{this\.start=\4\.fb\(\);this\.end=\4\.fb\(\);this\.\3=\4\.fb\(\)\}')
TIMES_NEW = r'\1.prototype.xh=function(\2){\2.Yw(this.start);\2.Yw(this.end);\2.Ya(this.\3)};\1.prototype.Eh=function(\4){this.start=\4.Fw();this.end=\4.Fw();this.\3=\4.fb()}'
TIMES_FIXED = re.compile(r'\.Yw\(this\.start\);\w\.Yw\(this\.end\);\w\.Ya\(this\.\w+\)\}')

# India (OFFICE-11). en-IN's entry in the table of regions gives the name of the field that holds a region's name.
INDIA = 'en-IN'
INDIA_DATE = 'dd-mmm-yy'
INDIA_CULTURE = re.compile(r'16393:\{(\w+):16393,(\w+):"en-IN",')
# The end of the reader of typed dates: the format is the region's short date, then two-digit years are widened.
TYPED_FAULT = re.compile(r'(\w+)\.(\w+)=(\w+)\((\w+)\)\}null!=\1\.y&&\(30>\1\.y\?\1\.y=2E3\+\1\.y:100>\1\.y&&\(\1\.y=1900\+\1\.y\)\)')
TYPED_FIXED = re.compile(r'(\w+)\.(\w+)="en-IN"===(\w+)\.\w+\?"dd-mmm-yy":\w+\(\3\)\}null!=\1\.y&&\(30>\1\.y\?')
# en-IN's own list of date formats (Format cells, Date), as text with one backslash before each dash.
LIST_FAULT = '16393:"[$-14009]dd\\\\-mm\\\\-yyyy;@{'
LIST_NEW = '16393:"[$-14009]dd\\\\-mmm\\\\-yy;@{[$-14009]dd\\\\-mm\\\\-yyyy;@{'

REGISTER = {'date-filter': 'OFFICE-8', 'time-of-day': 'OFFICE-8', 'india-typed-date': 'OFFICE-11',
            'india-date-list': 'OFFICE-11'}


def correct_one(text, fault, replacement, fixed):
    if len(fault.findall(text)) == 1:
        return fault.sub(replacement, text), 'patched'
    return text, 'already' if len(fixed.findall(text)) == 1 else 'unknown'


def date_filter(text):
    if len(FAULT.findall(text)) == 1:
        return FAULT.sub(r'var \1=new \2;\1.Eh(\4);this.\3.push(\1)', text), 'patched'
    classes = {found[0] for found in DATE_ELEM.findall(text)}
    if len(classes) == 1:
        own = re.compile(r'var (\w+)=new ' + re.escape(classes.pop()) + r';\1\.Eh\((\w+)\);this\.(\w+)\.push\(\1\)')
        return text, 'already' if len(own.findall(text)) == 1 else 'unknown'
    return text, 'already' if len(FIXED.findall(text)) == 1 else 'unknown'   # no element reader found: the old test


def india_typed_date(text):
    cultures = INDIA_CULTURE.findall(text)
    if len(cultures) != 1:
        return text, 'unknown'
    name = cultures[0][1]

    def to_india(match):
        obj, field, short_date, culture = match.groups()
        return (f'{obj}.{field}="{INDIA}"==={culture}.{name}?"{INDIA_DATE}":{short_date}({culture})'
                + match.group(0)[match.group(0).index('}'):])
    return correct_one(text, TYPED_FAULT, to_india, TYPED_FIXED)


def india_date_list(text):
    if text.count(LIST_FAULT) == 1:
        return text.replace(LIST_FAULT, LIST_NEW), 'patched'
    return text, 'already' if text.count(LIST_NEW) == 1 else 'unknown'


def corrected(text):
    """(new text, {correction: 'patched' | 'already' | 'unknown'})."""
    text, empty = date_filter(text)
    text, times = correct_one(text, TIMES_FAULT, TIMES_NEW, TIMES_FIXED)
    text, typed = india_typed_date(text)
    text, listed = india_date_list(text)
    return text, {'date-filter': empty, 'time-of-day': times, 'india-typed-date': typed, 'india-date-list': listed}


def refresh_gzip(target, data):
    """Write `<target>.gz` again when it does not hold `data`: the web server sends that copy to browsers."""
    packed = target.with_name(target.name + '.gz')
    if packed.exists():
        try:
            if gzip.decompress(packed.read_bytes()) == data:
                return False
        except (OSError, EOFError):
            pass
        packed.chmod(0o644)
    packed.write_bytes(gzip.compress(data, compresslevel=9))
    packed.chmod(0o444)
    return True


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
    try:
        if refresh_gzip(target, target.read_bytes()):
            print('cloud-integrations: compressed copy for browsers written again')
    except OSError as error:
        print(f'cloud-integrations: compressed copy for browsers NOT written ({error}); browsers may get the old '
              'script (register OFFICE-11)', file=sys.stderr)
    for name, state in states.items():
        if state == 'unknown':
            print(f'cloud-integrations: {name} correction NOT applied: this editor build is different '
                  f'(register {REGISTER[name]})', file=sys.stderr)
        else:
            print(f'cloud-integrations: {name} correction {state}')
    return 1 if 'unknown' in states.values() else 0


if __name__ == '__main__':
    sys.exit(main())
