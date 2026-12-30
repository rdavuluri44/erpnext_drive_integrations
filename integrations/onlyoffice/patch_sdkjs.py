#!/usr/bin/env python3
"""Corrections to ONLYOFFICE's built spreadsheet script, made at container start (P61, register OFFICE-8, OFFICE-11, OFFICE-14
to OFFICE-21).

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
Now one check stands where every reader gets its entry (owner, 30 December 2026): a missing entry is made, a column with
no filter inside is left out ("reading 'FH'", "reading 'IU'": the page's own guard, OFFICE-2, comes too late when the file is
read in one go with the script), and an entry for a table that is gone does nothing.

Start clean (owner, 30 December 2026, register OFFICE-16). A stored view named "Private - ..." is not loaded, so nobody meets
an old fault or old hidden rows; the person's own view is made anew at the first filter. Every other view stays.

The words of a filter (30 December 2026, register OFFICE-17). `Filters.Write_ToBinary2` writes them as numbers, so a view made
from a sheet filtered by words was saved with "0" and hid every row. Now they are written as text.

A redraw while the document is loaded again (30 December 2026, register OFFICE-18) is left out; the end of the loading draws.
Rows a filter left hidden in a view after its buttons were switched off are shown again (30 December 2026, register OFFICE-19).

A table whose file spells out its heading row, headerRowCount="1" (owner, 31 December 2026, register OFFICE-20): read as if it were left out,
which means the same. Else a sort moves the headings into the rows, and a record is lost when the file is opened again.

A table renamed while sheet views filter it (owner, 31 December 2026, register OFFICE-21): the views, which know a table by its name, go along.

The change record: `time-of-day` and `filter-words` change its bytes; `view-without-entry` and `start-clean` change what it is applied to.
The server makes the same changes again when it saves, so server and browsers must run the same file; they do after a restart
and with every tab loaded again.

Runs inside the editor container before it starts, on the build named in BUILD only. Each correction applies only when the built file holds its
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

# Made and tried for this build only; in any other nothing is changed, and the watch says so.
BUILD = 'Version: 10.0.0 (build:169)'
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

# One check for every sheet view (OFFICE-15), by the names of 10.0.0 build 169. Everything that reads a view gets its entry for a
# table or range from one lookup (Worksheet.rfb, CT_NamedSheetView.P_d), so the check stands there and at the opening:
# - ufEntry: no entry for a table of the sheet or for its range: one is made, without any column.
# - ufSound: a column with no filter inside is left out, whether it came with the file, from a colleague or in this visit.
# - at the opening an entry for a table or range that is gone is left out; when buttons are switched on, or off and taken
#   back, an entry left under the same name (a table renamed, another one given its name) gives way to the one put in.
# Where the empty columns were made: OK with everything ticked, on a column without a filter (VIEW_MADE).
VIEW_START = 'Y.prototype.rfb=function(I,x,H){'
VIEW_LOOK = '?(x=this.D6a(x))?x.P_d(I):null:null'
VIEW_FOUND = 'if(this.vT[r].Vp===q)return this.vT[r];'
VIEW_SOUND = 'd.prototype.M0e=function(q,r){'
VIEW_OPEN = 'for(var t=0;t<this.vT.length;++t)this.vT[t].F_(q);'
VIEW_BUTTONS = 'b.prototype.nQd=function(q){var r=new d;r.Me(q);this.vT.push(r)}'
VIEW_BACK = '(A=pa.D6a(Q.Jib))&&Ha&&A.vT.push(Q.from)'
VIEW_MADE = 'za.filter=Na,jb.wB.push(za)}else'
VIEW_COLUMN = 'Na.wB&&Na.wB.length&&U(Na.wB,!0,jb)'
VIEW_RULES = 'if(this.wNa)for(t=0;t<this.wNa.length'
VIEW_RELIES_ON = (
    'if(jb=Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))if(U=jb.clone(),Na=jb.M0e(ta.FH,!0)){var ab=Na.index;',
    'wa&&jb&&ab!==b&&jb.wB[ab]&&(!1!==jb.wB[ab].filter.bY?jb.wB.splice(ab,1):jb.wB[ab].filter.ap())',   # nothing filtered: the column goes
    'Y.prototype.D6a=function(I){var x=this.SQ;', 'Y.prototype.pQj=function(I){return(I=this.rfb(I))&&I.wB?I.wB:null}',
    'x=H?H:x?this.zOj(x):this.ZJ;if(null!==x)return Asc.fxb.prototype.P_d', 'this.SQ.forEach(function(lb){lb.F_(x,Wa)',
    'b.prototype.P_d=function(q){if(!this.vT)return null;q||(q="0");',           # the view's entries, found by the table's name
    'b.prototype.F_=function(q,r){', 'window.Asc.CT_NsvFilter=window.Asc.ILf=d;',
    'd.prototype.Me=function(q){if(q&&(q.XN()?(this.bd=q.zb,this.Vp="0"):(this.bd=q.zb,this.Vp=q.Cp,', 'd.prototype.clone=function(q){var r=new d,t;if(this.wB)',
    'if(0!==this.cCa){if(r=q[this.cCa])this.Vp=r.Cp}else this.Vp=',              # a table that is gone: the entry stays without a name
)
VIEW_CHANGES = (
    (VIEW_START, 'Y.prototype.ufEntry=function(v,I){var t=null;if(I&&"0"!==I)for(var H=0;H<this.$e.length&&!t;H++)this.$e[H].Cp===I&&'
     '(t=this.$e[H]);else t=this.gf;if(!t||!v.vT)return null;var f=new Asc.ILf;f.Me(t);f.wB=[];v.vT.push(f);return f};' + VIEW_START),
    (VIEW_LOOK, '?(x=this.D6a(x))?x.P_d(I)||this.ufEntry(x,I):null:null'),
    (VIEW_FOUND, 'if(this.vT[r].Vp===q)return this.vT[r].ufSound();'),
    (VIEW_SOUND, 'd.prototype.ufSound=function(){function q(r){return!(!r||!r.filter)}this.wB||(this.wB=[]);'
     'this.wB.every(q)||(this.wB=this.wB.filter(q));return this};' + VIEW_SOUND),
    (VIEW_OPEN, VIEW_OPEN + 'this.vT=this.vT.filter(function(k){k.ufSound();return!!("0"===k.Vp?r.gf:k.Vp)});'),
    (VIEW_BUTTONS, 'b.prototype.nQd=function(q){var r=new d;r.Me(q);this.vT=this.vT.filter(function(t){return t.Vp!==r.Vp});this.vT.push(r)}'),
    (VIEW_BACK, '(A=pa.D6a(Q.Jib))&&Ha&&(A.vT=A.vT.filter(function(t){return t.Vp!==Q.from.Vp})).push(Q.from)'),
    (VIEW_MADE, 'za.filter=Na,ab=jb.wB.push(za)-1}else'),
    (VIEW_COLUMN, 'Na&&' + VIEW_COLUMN),
    (VIEW_RULES, VIEW_RULES.replace('for(', 'for(r.wNa=[],')),
)

# "Start clean" (OFFICE-16): a stored view named "Private - ..." is not loaded. Views get their numbers while the file is read, before
# this, so the numbers of the others stay. ufGone keeps the left-out ones where nothing shows or saves them: a change
# recorded before the correction was in still finds its view by number (D6a) instead of landing in Default.
OWN_VIEW = 'Private - '
CLEAN_OPEN = 'this.SQ.forEach(function(lb){lb.F_(x,Wa)});'
CLEAN_FIND = 'if(I===x[H].Sc())return x[H];return null}'
CLEAN_DELETE = 'var H=this.SQ;if(H&&I)for(var R=0,va=0;va<I.length;va++)if(I[va])'
CLEAN_BY_NAME = 'if(jb=Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))'
CLEAN_SAME = 'fb=null!==za&&ma===Ga;'                          # whether a change belongs to the view that is active: told by its name
CLEAN_RELIES_ON = (
    'Y.prototype.F_=function(I,x,H,R,va,La){var Wa=this;', 'this.id=AscCommon.Oia();this.gCc=this.mR=this.ws=null;this.Xa=AscCommon.Cl.Nx()',
    'case 0:this.name=q.kc();break;case 1:this.id=', 'Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null,', 'Cb.SQ=vb.AGa;', 'kf.AGa=vb.SQ;',
)
CLEAN_CHANGES = (
    (CLEAN_OPEN, 'this.ufGone=[];this.SQ=this.SQ.filter(function(lb){if(0!==String(lb.name).indexOf("' + OWN_VIEW + '"))return!0;'
     'lb.ufGone=!0;Wa.ufGone.push(lb);return!1});this.SQ.concat(this.ufGone).forEach(function(lb){lb.F_(x,Wa)});'),
    (CLEAN_FIND, 'if(I===x[H].Sc())return x[H];if(x=this.ufGone)for(H=0;H<x.length;H++)if(I===x[H].Sc())return x[H];return null}'),
    (CLEAN_DELETE, CLEAN_DELETE.replace('if(I[va])', 'if(I[va]&&!I[va].ufGone)')),
    (CLEAN_BY_NAME, 'if(jb=Ga&&Ua!==Pa.D6a(D.AGa)?Pa.rfb(ta.filter.Cp,null,D.AGa):Pa.rfb(ta.filter.Cp))'),
    (CLEAN_SAME, 'fb=null!==za&&Ua===Pa.D6a(D.AGa);'),
)

# The words of a filter in the change record (OFFICE-17): written as numbers, so every word became 0. The new form says so by a
# count below zero; a record in the old form is still read.
WORDS_WRITE = 'L.Ya(Fa);for(Eb in this.cva)L.Ya(Eb)'
WORDS_READ = 'if(L.Ra()){var Eb=L.fb();for(Fa=0;Fa<Eb;++Fa)this.cva[L.fb()]=!0}'
WORDS_CHANGES = (
    (WORDS_WRITE, 'L.Ya(-1-Fa);for(Eb in this.cva)L.Ub(Eb)'),
    (WORDS_READ, 'if(L.Ra()){var Eb=L.fb(),uf=0>Eb;uf&&(Eb=-1-Eb);for(Fa=0;Fa<Eb;++Fa)this.cva[uf?L.kc():L.fb()]=!0}'),
)
WORDS_RELIES_ON = ('this.Ya=function(Ka){this.HS(4);', 'q.Ub(this.name);q.Ub(this.id)}', 'this.name=q.kc();this.id=q.kc()}')

# A redraw while the document is being loaded again (OFFICE-18): without the workbook's standard font there is nothing to draw.
REDRAW = 'g.prototype.resize=function(){if(this.yJe())'
REDRAW_CHANGES = ((REDRAW, REDRAW.replace('{if(', '{if(!this.Rb.lX&&!AscCommonExcel.YW.Umc.font)return;if(')),)
REDRAW_RELIES_ON = ('a.AscCommonExcel.YW=Bc;', 'Bc.Umc.font.c', 'this.Rb.lX&&!this.model.Wu')

# What a filter leaves behind (OFFICE-19). A view hides rows with a mark of its own (64), which counts only while a filter lies over the
# row. Buttons switched off take the filter away first, so the marks stay, and the next filter there hides the old rows again.
# - ufMarks: before a filter is put anywhere, marks on rows with no filter over them are taken away. They don't count at that moment, so nothing on
#   a screen changes; a row hidden by hand or in a closed group under a filter keeps its mark.
# - a filter, or taking one away, in a view that is gone is left out; it filtered Default, for everybody, or stopped.
# - a table's own button and window go before those of a range filter that lies over the table.
LEFT_ON = 'wza:function(D,S,wa,Pa,la,ja){var ka=this.Ja,'
LEFT_FIRST = 'oa||(oa=ta.filter.wza());var jb;'
LEFT_GONE = 'if(null!==ta.filter){var za=Pa.ZJ,'
LEFT_CLEAR = 'fj:function(D,S){k.bu();this.Qhb=S.Qhb;switch(D){'      # every recorded change of a filter; B2g, N6e: one taken away; iwb: the view it was made in
LEFT_KEYS = 'var J=this.model,V=this.model.getSelection().Zg,sa={mka:0,id:null},N=J.gf;'
LEFT_MOUSE = 'ha.gf&&ha.gf.zb&&ba(ha.gf,null);if(ha.$e&&ha.$e.length&&!da)for('
LEFT_RELIES_ON = (
    '0!==((L?64:2)&this.flags)', 'Fa=Fa?64:2;this.flags=!0===L?this.flags|Fa:this.flags&~Fa;', 'H.Moa(I)?(x(H),H.d4(!0)):x(null)}',
    'S={table:Pa,id:wa};break}}return S}', 'Fdd:function(D,S,wa,Pa){function la(za){', 'S.iwb?S.iwb:null);this.QKb=!1;break;', 'case AscCH.N6e:this.cdd(S.WF,S.displayName,S.iwb?S.iwb:null)', 'Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null,',
)
LEFT_CHANGES = (
    (LEFT_ON, 'ufMarks:function(){var U=this,S=this.Ja;function g(R){R&&R.flags&64&&!U.Fdd(R.index)&&R.zS(!1,!0)}for(var r=0;r<=S.Eo;r++)S.r4a(r,g)},' + LEFT_ON.replace('{var', '{this.ufMarks();var')),
    (LEFT_FIRST, 'oa||(this.ufMarks(),oa=ta.filter.wza());var jb;'),
    (LEFT_GONE, 'if(null!==ta.filter&&(!D.AGa||Pa.D6a(D.AGa))){var za=Pa.ZJ,'),
    (LEFT_CLEAR, LEFT_CLEAR.replace('{k.bu', '{if((AscCH.B2g===D||AscCH.N6e===D)&&S.iwb&&!this.Ja.D6a(S.iwb))return;k.bu')),
    (LEFT_KEYS, LEFT_KEYS + 'var uf=J.Vf&&J.Vf.eid();uf&&uf.table.gf&&uf.table.gf.zb.r1===V.Fa&&(N=null);'),
    (LEFT_MOUSE, LEFT_MOUSE.replace('&&!da)', ')')),
)
# The heading row of a table (OFFICE-20). Inside the editor "no number" is a heading row and 0 is none; it sets nothing else itself. A file may
# spell the 1 out, and then half the places (sorting, the ribbon's "Header row") take the headings for a record. Read here, once, for all of them:
# files, a pasted table and a table in a change record come through this one reader. More than 1 counts as one row, all the editor knows.
HEADING_READ = 'Ma.LK==jc?Vb.LK=this.stream.Ue():'
HEADING_CHANGES = ((HEADING_READ, HEADING_READ[:-1] + '?null:0:'),)
HEADING_RELIES_ON = (
    'return null===this.LK||0<this.LK}', '(this.zb.ka,null===this.LK?this.zb.r1+1:this.zb.r1,',      # the two ways it is asked
    'za.LK=null===za.LK?0:null', 'null!=Kb.LK&&this.qa.ta(Ma.LK,',                                   # the ribbon sets 0 or nothing; nothing is not written
)

# A table renamed (OFFICE-21). A view finds its filters by the table's name (Vp), and the renaming (NUd) forgot the views: rows stayed hidden and the
# filter window showed no filter. ufRenamed gives every view of the sheet the new name, also those "start clean" keeps aside. An entry left under
# the new name by a table that is gone goes first; when another table there has the new name, nothing is touched. Colleagues, undo, redo
# and the server's save all come through NUd.
RENAME_START = 'NUd:function(D,S){var wa=this.gra(D),Pa=this.Ja;'
RENAME_DONE = 'wa.jVe(S);Pa.tVe(la.Cp,S);'
RENAME_CHANGES = (
    (RENAME_START, 'ufRenamed:function(D,S,T){var x=this.Ja;D===S||x.$e.some(function(t){return t!==T&&t.Cp===S})||(x.SQ||[]).concat(x.ufGone||[]).forEach('
     'function(v){v.vT&&(v.vT=v.vT.filter(function(f){return f.Vp!==S}),v.vT.forEach(function(f){f.Vp===D&&(f.Vp=S)}))})},' + RENAME_START),
    (RENAME_DONE, RENAME_DONE.replace('Pa.tVe', 'this.ufRenamed(la.Cp,S,wa);Pa.tVe')),
)
RENAME_RELIES_ON = ('Pa.Aa.Ve.Dha(S,null))return!1;var la=wa.clone(null);', 'ma.prototype.jVe=function(L){this.Cp=L}', 'if(this.vT[r].Vp===q)return this.vT[r]',
                    'Y.prototype.D6a=function(I){var x=this.SQ;')

REGISTER = {'date-filter': 'OFFICE-8', 'time-of-day': 'OFFICE-8', 'india-typed-date': 'OFFICE-11',
            'india-date-list': 'OFFICE-11', 'merged-row-height': 'OFFICE-14', 'view-without-entry': 'OFFICE-15',
            'start-clean': 'OFFICE-16', 'filter-words': 'OFFICE-17', 'redraw-while-loading': 'OFFICE-18',
            'filter-leftovers': 'OFFICE-19', 'table-heading': 'OFFICE-20',
            'table-renamed': 'OFFICE-21'}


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


def all_or_none(text, changes, relies_on):
    """Every change or none; each original must stand there exactly once."""
    if all(text.count(new) == 1 for _, new in changes):
        return text, 'already'
    if any(text.count(old) != 1 for old, _ in changes) or any(piece not in text for piece in relies_on):
        return text, 'unknown'
    for old, new in changes:
        text = text.replace(old, new)
    return text, 'patched'


def view_without_entry(text):
    return all_or_none(text, VIEW_CHANGES, VIEW_RELIES_ON)


def start_clean(text):
    return all_or_none(text, CLEAN_CHANGES, CLEAN_RELIES_ON)


def filter_words(text):
    return all_or_none(text, WORDS_CHANGES, WORDS_RELIES_ON)


def redraw_while_loading(text):
    return all_or_none(text, REDRAW_CHANGES, REDRAW_RELIES_ON)


def filter_leftovers(text):
    return all_or_none(text, LEFT_CHANGES, LEFT_RELIES_ON)


def table_heading(text):
    return all_or_none(text, HEADING_CHANGES, HEADING_RELIES_ON)


def table_renamed(text):
    return all_or_none(text, RENAME_CHANGES, RENAME_RELIES_ON)


OFF = os.environ.get('OFF', '').split()          # trial only: corrections left out


def corrected(text):
    """(new text, {correction: 'patched' | 'already' | 'unknown'})."""
    text, empty = date_filter(text) if 'date-filter' not in OFF else (text, 'off')
    text, times = correct_one(text, TIMES_FAULT, TIMES_NEW, TIMES_FIXED)
    text, typed = india_typed_date(text)
    text, listed = india_date_list(text)
    text, fitted = merged_row_height(text) if 'merged-row-height' not in OFF else (text, 'off')
    text, viewed = view_without_entry(text) if 'view-without-entry' not in OFF else (text, 'off')
    text, clean = start_clean(text) if 'start-clean' not in OFF else (text, 'off')
    text, words = filter_words(text) if 'filter-words' not in OFF else (text, 'off')
    text, redraw = redraw_while_loading(text) if 'redraw-while-loading' not in OFF else (text, 'off')
    text, left = filter_leftovers(text) if 'filter-leftovers' not in OFF else (text, 'off')
    text, heading = table_heading(text) if 'table-heading' not in OFF else (text, 'off')
    text, renamed = table_renamed(text) if 'table-renamed' not in OFF else (text, 'off')
    return text, {'date-filter': empty, 'time-of-day': times, 'india-typed-date': typed, 'india-date-list': listed,
                  'merged-row-height': fitted, 'view-without-entry': viewed, 'start-clean': clean, 'filter-words': words,
                  'redraw-while-loading': redraw, 'filter-leftovers': left, 'table-heading': heading,
                  'table-renamed': renamed}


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
    if BUILD.encode() not in data[:1000]:
        return ['all of them: another editor build, not ' + BUILD]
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
    if BUILD not in text[:1000]:
        for name, entry in REGISTER.items():
            print(f'cloud-integrations: {name} correction NOT applied: this editor build is different (register {entry})', file=sys.stderr)
        return 1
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
