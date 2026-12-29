#!/usr/bin/env python3
"""Corrections to ONLYOFFICE's built spreadsheet script, made at container start (P61, register OFFICE-8, OFFICE-11, OFFICE-14
and OFFICE-15).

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

"Auto fit row height" and merged cells (owner, 29 December 2026, register OFFICE-14). The editor measures a merged, wrapped
text in full and then counts one line of it, as Microsoft does, so the command cut the text off. After the command
has fitted the rows as before, a row with such a cell gets the height of the whole text, kept like a height set by
hand (else the next change would make it one line again), in the same undo step. Only the command does this; rows
nobody fits keep their height. Left as they are: hidden rows, turned text, cells merged over several rows.

A filter in a sheet view that does not know the table (owner, 29 December 2026, register OFFICE-15). A view keeps an
entry for each table and filter range of its sheet. When the entry is missing (after a table was renamed, or made
outside this editor), `applyAutoFilter` (cell/model/autofilters.js) throws "reading 'mMg'" and the editor stops.
Now the view gets an empty entry at that first filter. Two neighbours: inserting or deleting a column with such a view
("reading 'wB'") passes over it, and a view with a stored sort rule can be copied ("setting '0'").
The server makes the same changes again when it saves, so it must run the same script; it does.

Runs inside the editor container before it starts. Each correction applies only when the built file holds its
original code exactly once; otherwise that correction is left out, the script says so and the editor starts as it
is. The compiled script cache is rebuilt afterwards, because the server would otherwise keep running the old code,
and the compressed copy that the web server sends to browsers (`sdk-all.js.gz`) is written again whenever it no
longer matches the script.
"""
import gzip
import json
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

# "Auto fit row height" (OFFICE-14), cell/view/WorksheetView.js autoFitRowHeight. The names are those of 10.0.0 build 169.
# Every piece the correction relies on must stand there exactly as below; any other build is left alone.
FIT_START = 'k.prototype.sSe=function(J,V){if(this.model.pT(new Asc.Range(0,J,la,V)))'
FIT_CHOICE = 'ha=function(C){if(!1!==C){for(C=J;C<=V&&!N.model.s0d(C);++C);V<C?(N.zV(new Asc.Range(0,J,la,V)),N.fd(),'
FIT_DONE = 'N.model.Iwk(J,V),N.zV(new Asc.Range(0,J,la,V)),N.fd(),ba&&'
FIT_RELIES_ON = (
    'k.prototype.occ=function(J,V,sa){',                                          # measures a cell; sa: only gives the result
    'qa=sa?new n:this.Fqg(J,V);', 'qa.flags=M;qa.gfa=A;', 'qa.angle=pa;', 'if(sa)return qa;', 'M.bwd=pa===AscCommonExcel.OWb',
    'ha=J.flags&&J.flags.dWg(),C=ha&Nb.rows,da=J.gfa,qa=null;if(ha&&J.flags.Efa)',   # the one line of a merged, wrapped text
    'this.T0a||AscCommonExcel.Lpb(this.y8c(V))', 'Math.min(this.Qod,Math.max(qa,C))', 'M=this.model.LEa,this.model.LEa=!0',
    '.5<=this.Po()&&this.model.opc(AscCommonExcel.EDb(C),V,V,!1)',
    '.prototype.s0d=function(I){var x=!1;this.aob(I,function(H){x=H?H.gC()?!0:H.v6a():!1});return x}',   # gC: the row is hidden
    'Y.prototype.opc=function(I,x,H,R){if(0==I)this.V_(!0,x,H);', '(!R||Hb.v6a())',                    # its 4th value: set by hand
    '.prototype.eWg=function(I){return this.uE.get(I)}', 'oc.Ta.yF(L)&&(Fa.all.push(oc)', 'this.model.t0d(N.r1,0,N.r2,la,function(M){', 'M.xUa(K);for(var A;A=M.next();)',
)
# ufRows: the rows J to V with a merged, wrapped text in one row, each with the height of its text (pixels at 100 %); null: none.
# A row that was never on the screen has not been measured by the editor, so its other cells count here too.
# ufKeep: gives those rows that height when the fitted one is lower.
# Neither may throw: ufKeep stands inside the editor's undo step, which has to be closed whatever happens.
FIT_NEW = (
    'k.prototype.ufRows=function(J,V){try{var N=this,D={},R=[];if(.5>N.Po())return null;'
    'N.model.eWg(new Asc.Range(0,J,la,V)).all.forEach(function(e){var m=e.Ta,q=m.r1,z=!1;'
    'if(q!==m.r2||m.sa>=N.cols.length)return;N.model.aob(q,function(H){z=H?H.gC():!1});if(z)return;'
    'var c=N.occ(m.ka,q,!0);if(c&&c.gfa&&c.flags.Efa&&!c.angle&&!c.flags.bwd)D[q]=Math.max(D[q]||0,c.gfa.height)});'
    'Object.keys(D).forEach(function(i){var q=+i,h=D[i];if(q>=N.rows.length)N.model.t0d(q,0,q,la,function(M){M.xUa(q);'
    'for(var A;A=M.next();){var c=N.occ(A.ic,q,!0);c&&c.gfa&&!c.angle&&!(c.flags.dWg()&Nb.rows)&&(h=Math.max(h,c.gfa.height))}});'
    'R.push([q,h])});return R.length?R:null}catch(e){return null}};'
    'k.prototype.ufKeep=function(R,J,V){var N=this,x=N.model.LEa,y=!1;if(R)try{N.model.LEa=!0;R.forEach(function(q){var h=Math.min(N.Qod,q[1]);'
    'h>AscCommonExcel.Lpb(N.y8c(q[0]))&&(N.model.opc(AscCommonExcel.EDb(h),q[0],q[0],!0),y=!0)});N.model.LEa=x;'
    'y&&(N.zV(new Asc.Range(0,J,la,V)),N.fd())}catch(e){}finally{N.model.LEa=x}};')
FIT_CHANGES = (
    (FIT_START, FIT_NEW + FIT_START),
    (FIT_CHOICE, FIT_CHOICE.replace('{for(', '{var uf=N.ufRows(J,V);for(').replace('V<C?', 'V<C&&!uf?')),
    (FIT_DONE, FIT_DONE.replace('N.fd(),', 'N.fd(),N.ufKeep(uf,J,V),')),
)

# A filter in a view without an entry for the table (OFFICE-15), by the names of 10.0.0 build 169.
VIEW_START = 'Edc:function(D,S,wa){var Pa=this.Ja,'
VIEW_LOOK = 'if(jb=Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))if(U=jb.clone()'
VIEW_COLUMN = 'Na.wB&&Na.wB.length&&U(Na.wB,!0,jb)'
VIEW_RULES = 'if(this.wNa)for(t=0;t<this.wNa.length'
VIEW_RELIES_ON = (
    'var za=Pa.ZJ,', 'Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null,',                     # the active view; the view of a change made again
    'Y.prototype.D6a=function(I){var x=this.SQ;', 'Y.prototype.rfb=function(I,x,H){',
    'b.prototype.P_d=function(q){if(!this.vT)return null;q||(q="0");',           # the view's entries, found by the table's name
    'window.Asc.CT_NsvFilter=window.Asc.ILf=d;', 'd.prototype.Me=function(q){if(q&&(q.XN()?(this.bd=q.zb,this.Vp="0"):(this.bd=q.zb,this.Vp=q.Cp,',
    'd.prototype.clone=function(q){var r=new d,t;if(this.wB)',
)
# ufView: the new entry holds no column, because such a view showed the table unfiltered until now.
VIEW_CHANGES = (
    (VIEW_START, 'ufView:function(w,i,t){var v=w.D6a(i);if(!v||!v.vT)return null;var f=new Asc.ILf;f.Me(t);f.wB=[];v.vT.push(f);return f},'
     + VIEW_START),
    (VIEW_LOOK, 'if(jb=(Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))||this.ufView(Pa,Ga&&Ga!==ma?D.AGa:za,ta.filter))if(U=jb.clone()'),
    (VIEW_COLUMN, 'Na&&' + VIEW_COLUMN),
    (VIEW_RULES, VIEW_RULES.replace('for(', 'for(r.wNa=[],')),
)

REGISTER = {'date-filter': 'OFFICE-8', 'time-of-day': 'OFFICE-8', 'india-typed-date': 'OFFICE-11',
            'india-date-list': 'OFFICE-11', 'merged-row-height': 'OFFICE-14', 'view-without-entry': 'OFFICE-15'}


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


def merged_row_height(text):
    if all(text.count(new) == 1 for _, new in FIT_CHANGES):
        return text, 'already'
    if any(text.count(old) != 1 for old, _ in FIT_CHANGES) or any(piece not in text for piece in FIT_RELIES_ON):
        return text, 'unknown'
    for old, new in FIT_CHANGES:
        text = text.replace(old, new)
    return text, 'patched'


def view_without_entry(text):
    if all(text.count(new) == 1 for _, new in VIEW_CHANGES):
        return text, 'already'
    if any(text.count(old) != 1 for old, _ in VIEW_CHANGES) or any(piece not in text for piece in VIEW_RELIES_ON):
        return text, 'unknown'
    for old, new in VIEW_CHANGES:
        text = text.replace(old, new)
    return text, 'patched'


def corrected(text):
    """(new text, {correction: 'patched' | 'already' | 'unknown'})."""
    text, empty = date_filter(text)
    text, times = correct_one(text, TIMES_FAULT, TIMES_NEW, TIMES_FIXED)
    text, typed = india_typed_date(text)
    text, listed = india_date_list(text)
    text, fitted = merged_row_height(text)
    text, viewed = view_without_entry(text)
    return text, {'date-filter': empty, 'time-of-day': times, 'india-typed-date': typed, 'india-date-list': listed,
                  'merged-row-height': fitted, 'view-without-entry': viewed}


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


def missing(target):
    """What the running editor lacks, in words; writes nothing. tools/editor_safety.py asks every five minutes (`--check`)."""
    data = target.read_bytes()
    states = corrected(data.decode('utf-8', 'surrogateescape'))[1]
    found = [f'{name} (register {REGISTER[name]})' for name, state in states.items() if state != 'already']
    packed = target.with_name(target.name + '.gz')
    try:
        if packed.exists() and gzip.decompress(packed.read_bytes()) != data:
            raise OSError
    except (OSError, EOFError):
        found.append('the browsers get an older script (register OFFICE-11)')
    return found


def main():
    target = ROOT / 'sdkjs/cell/sdk-all.js'
    if '--check' in sys.argv[1:]:
        print(json.dumps(missing(target)))
        return 0
    text = target.read_text(encoding='utf-8', errors='surrogateescape')
    new, states = corrected(text)
    caches = [target.with_suffix(suffix) for suffix in ('.bin', '.cache')]
    if new != text:
        # Stopped half-way, nothing may be left that disagrees: the caches of the old text go first, the script comes whole.
        for cache in caches:
            cache.unlink(missing_ok=True)
        whole = target.with_name(target.name + '.new')
        whole.write_text(new, encoding='utf-8', errors='surrogateescape')
        whole.chmod(0o444)
        os.replace(whole, target)
    if new != text or not any(cache.exists() for cache in caches):
        try:
            failed = subprocess.run([str(ROOT / 'server/FileConverter/bin/x2t'), '-create-js-cache']).returncode
        except OSError as error:
            failed = error
        if failed:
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
