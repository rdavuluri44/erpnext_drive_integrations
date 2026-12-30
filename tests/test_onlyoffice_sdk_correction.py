"""P61, register OFFICE-8: the one-statement correction of ONLYOFFICE's date-filter fault; register OFFICE-11: India
dates dd-mmm-yy; register OFFICE-14: "Auto fit row height" for merged, wrapped cells; register OFFICE-15: one check for
every sheet view; register OFFICE-16: "Private - ..." views are not loaded; register OFFICE-17: the words of a filter; register OFFICE-18: no
redraw while the document is loaded again; register OFFICE-19: what a filter leaves behind; register OFFICE-20:
a table whose file spells out its heading row; register OFFICE-21: a table renamed while views filter it."""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'integrations/onlyoffice'))
import patch_sdkjs  # noqa: E402

FAULT = 'a();for(;;){var cc=new ya;this.dda.push(cc.Eh(L))}b()'


TIMES = ('ya.prototype.xh=function(L){L.Ya(this.start);L.Ya(this.end);L.Ya(this.fAa)};'
         'ya.prototype.Eh=function(L){this.start=L.fb();this.end=L.fb();this.fAa=L.fb()}')


class Correction(unittest.TestCase):
    def test_the_element_is_read_then_stored(self):
        new, states = patch_sdkjs.corrected(FAULT)
        self.assertEqual(states['date-filter'], 'patched')
        self.assertEqual(new, 'a();for(;;){var cc=new ya;cc.Eh(L);this.dda.push(cc)}b()')
        self.assertEqual(patch_sdkjs.corrected(new)[1]['date-filter'], 'already')

    def test_times_are_written_and_read_as_full_numbers(self):
        new, states = patch_sdkjs.corrected(FAULT + TIMES)
        self.assertEqual((states['date-filter'], states['time-of-day']), ('patched', 'patched'))
        self.assertIn('L.Yw(this.start);L.Yw(this.end);L.Ya(this.fAa)', new)
        self.assertIn('this.start=L.Fw();this.end=L.Fw();this.fAa=L.fb()', new)
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual((again, states['date-filter'], states['time-of-day']), (new, 'already', 'already'))

    def test_one_correction_does_not_depend_on_the_other(self):
        new, states = patch_sdkjs.corrected(FAULT)
        self.assertEqual(states['time-of-day'], 'unknown')
        self.assertIn('cc.Eh(L);this.dda.push(cc)', new)

    def test_an_already_corrected_file_says_so_among_ordinary_code_of_the_same_shape(self):
        # 22 December 2026: the editor's start log said "date-filter correction NOT applied" after every restart,
        # because the corrected shape is ordinary code elsewhere (15 times in 10.0.0 build 169).
        ordinary = ''.join(f'var e{i}=new Q{i};e{i}.Eh(L);this.q{i}.push(e{i});' for i in range(15))
        new, states = patch_sdkjs.corrected(ordinary + FAULT + TIMES)
        self.assertEqual((states['date-filter'], states['time-of-day']), ('patched', 'patched'))
        self.assertEqual(len(patch_sdkjs.FIXED.findall(new)), 16)
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual((again, states['date-filter'], states['time-of-day']), (new, 'already', 'already'))
        self.assertEqual(patch_sdkjs.corrected(ordinary + TIMES)[1]['date-filter'], 'unknown',
                         'ordinary code alone is not taken for the correction')

    def test_an_unknown_build_is_left_alone(self):
        for text in ('nothing here', FAULT + FAULT):
            self.assertEqual(patch_sdkjs.corrected(text), (text, {'date-filter': 'unknown', 'time-of-day': 'unknown',
                                                                  'india-typed-date': 'unknown',
                                                                  'india-date-list': 'unknown',
                                                                  **{name: 'unknown' for name in (
                                                                      'merged-row-height', 'view-without-entry', 'start-clean', 'filter-words',
                                                                      'redraw-while-loading', 'filter-leftovers', 'table-heading', 'table-renamed')}}))


# Shaped like 10.0.0 build 169: the region table, en-IN's list of date formats and the end of the typed-date reader.
CULTURES = ('15369:{lh:15369,Ea:"en-HK",Kh:"024"},16393:{lh:16393,Ea:"en-IN",Ni:2,pi:"-",Kh:"135"},'
            '16394:{lh:16394,Ea:"es-BO",Kh:"135"},')
LISTS = ('16385:"yyyy\\\\-mm\\\\-dd;@".split(","),16393:"[$-14009]dd\\\\-mm\\\\-yyyy;@{[$-14009]dd\\\\-mm\\\\-yy;@".split("{"),'
         '16394:\'dd/mm/yyyy;@{dd/mm/yy;@\'.split("{"),')
TYPED = ('else if(4==da||5==da)J.y=E;J.qub=P(Ja)}null!=J.y&&(30>J.y?J.y=2E3+J.y:100>J.y&&(J.y=1900+J.y))}0<X')
INDIA = CULTURES + LISTS + TYPED


class IndiaDates(unittest.TestCase):
    def test_typed_numbers_get_dd_mmm_yy_in_india_only(self):
        new, states = patch_sdkjs.corrected(INDIA)
        self.assertEqual(states['india-typed-date'], 'patched')
        self.assertIn('J.qub="en-IN"===Ja.Ea?"dd-mmm-yy":P(Ja)}null!=J.y&&(30>J.y?', new)
        self.assertIn('Kh:"135"},16394', new)            # the short date, which sets day-first reading, is unchanged

    def test_dd_mmm_yy_is_first_in_india_list_only(self):
        new, states = patch_sdkjs.corrected(INDIA)
        self.assertEqual(states['india-date-list'], 'patched')
        self.assertIn('16393:"[$-14009]dd\\\\-mmm\\\\-yy;@{[$-14009]dd\\\\-mm\\\\-yyyy;@{', new)
        self.assertIn('16394:\'dd/mm/yyyy;@{', new)
        self.assertIn('16385:"yyyy\\\\-mm\\\\-dd;@"', new)

    def test_india_is_applied_once(self):
        new = patch_sdkjs.corrected(INDIA)[0]
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual(again, new)
        self.assertEqual((states['india-typed-date'], states['india-date-list']), ('already', 'already'))

    def test_a_changed_build_is_left_alone(self):
        for text in (LISTS + TYPED, CULTURES + LISTS + TYPED + TYPED, CULTURES + TYPED.replace('2E3', '2000')):
            new, states = patch_sdkjs.corrected(text)
            self.assertEqual(states['india-typed-date'], 'unknown')
            self.assertNotIn('dd-mmm-yy', new)
        new, states = patch_sdkjs.corrected(CULTURES + TYPED)
        self.assertEqual(states['india-date-list'], 'unknown')
        self.assertEqual(states['india-typed-date'], 'patched')   # each correction stands alone

    def test_the_browsers_copy_is_written_again_when_it_differs(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'sdk-all.js'
            script.write_bytes(b'new')
            packed = Path(folder) / 'sdk-all.js.gz'
            packed.write_bytes(gzip.compress(b'old'))
            packed.chmod(0o444)
            self.assertTrue(patch_sdkjs.refresh_gzip(script, b'new'))
            self.assertEqual(gzip.decompress(packed.read_bytes()), b'new')
            self.assertFalse(patch_sdkjs.refresh_gzip(script, b'new'))
            packed.chmod(0o644)

    def test_an_unknown_build_says_so_with_its_register_entry(self):
        self.assertEqual(patch_sdkjs.REGISTER['india-typed-date'], 'OFFICE-11')
        self.assertEqual(patch_sdkjs.REGISTER['india-date-list'], 'OFFICE-11')


# The command of 10.0.0 build 169, word for word, in front of a small sheet that answers as the editor does: it fits a row
# to its ordinary cells and counts one line (20 px) of a merged, wrapped text.
COMMAND = (
    'k.prototype.sSe=function(J,V){if(this.model.pT(new Asc.Range(0,J,la,V)))this.model.Aa.cb.trigger("asc_onError",ya.Zb.MS,'
    'ya.Ae.Ye);else if(!this.model.Mn(Asc.jn.v3)){var sa=this.cb.trigger("getViewMode"),N=this,ba=null===J;if(null===J){'
    'var ha=this.model.Xd.yj();J=ha.r1;V=ha.r2}ha=function(C){if(!1!==C){for(C=J;C<=V&&!N.model.s0d(C);++C);'
    'V<C?(N.zV(new Asc.Range(0,J,la,V)),N.fd(),ba&&N.LXa(new Asc.Range(N.Xi.ka,J,N.Xi.sa,V))):(sa&&ta.bu(),ta.bf(),C=ta.iDa(),'
    'null!=C&&(C=C.clone(),C.assign(0,J,la,V),ta.UPa(C),ta.Qua(C)),ta.Vi(),N.model.Iwk(J,V),N.zV(new Asc.Range(0,J,la,V)),'
    'N.fd(),ba&&N.LXa(new Asc.Range(N.Xi.ka,J,N.Xi.sa,V)),ta.Qh(),sa&&ta.jt())}};sa?ha(!0):this.$T(ha)}};')
SHEET = """
const la = 99, log = [], px = pt => pt / .75, pt = p => p * .75;
const Asc = {Range: function (c1, r1, c2, r2) { this.ka = c1; this.r1 = r1; this.sa = c2; this.r2 = r2; }, jn: {}};
const AscCommonExcel = {Lpb: px, EDb: pt}, Nb = {rows: 2, cols: 1}, ya = {Zb: {}, Ae: {}};
const ta = {bu() { log.push('off') }, jt() { log.push('on') }, bf() { log.push('point') }, Vi() { log.push('start') }, Qh() { log.push('end') }, iDa() { return null }};
// rows: {height px, custom, hidden}; cells: {row, col, text px, wrap, angle, vertical, merged: [c1, r1, c2, r2], plain}
function k(rows, cells, o) {
  const N = this; this.o = o; this.rows = {length: o.loaded || 1000}; this.cols = {length: 50}; this.Qod = 545; this.Xi = {ka: 0, sa: 5};
  this.cb = {trigger: () => !!o.view}; this.data = rows;
  const row = r => rows[r] || (rows[r] = {px: 20});
  this.row = row; this.cells = cells;
  this.model = {LEa: false, Xd: {yj: () => ({r1: 0, r2: 20})}, Aa: {cb: {trigger: () => log.push('error')}},
    pT: () => !!o.others, Mn: () => !!o.locked,
    s0d: r => rows[r] ? !!(rows[r].hidden || rows[r].custom) : false,
    aob: (r, f) => f(rows[r] ? {gC: () => !!rows[r].hidden, v6a: () => !!rows[r].custom} : null),
    Iwk: (a, b) => { for (const r in rows) if (+r >= a && +r <= b) rows[r].custom = false },
    opc: (h, a, b, custom) => { if (o.breaks === 'keep') throw Error('keep'); log.push('row ' + a); Object.assign(row(a), {px: px(h), custom, hidden: false}) },
    eWg: q => ({all: cells.filter(c => c.merged && c.merged[1] <= q.r2 && c.merged[3] >= q.r1).map(c => ({Ta: new Asc.Range(...c.merged)}))}),
    t0d: (r1, c1, r2, c2, f) => { let r, i; f({xUa: q => { r = q; i = 0 }, next: () => cells.filter(c => c.row === r).map(c => ({ic: c.col}))[i++]}) }};
}
k.prototype = {Po() { return this.o.zoom || 1 }, y8c(r) { return pt(this.row(r).px) }, LXa() {}, $T(f) { f(!this.o.busy) },
  zV(q) { this.todo = q },
  fd() { for (let r = this.todo.r1; r <= this.todo.r2; r++) { const w = this.row(r); if (w.custom || w.hidden || r >= this.rows.length) continue;
    w.px = 20; for (const c of this.cells) if (c.row === r && !(c.merged && c.merged[1] !== c.merged[3])) w.px = Math.max(w.px, c.merged && c.wrap ? 20 : c.text) } },
  occ(col, r, only) { if (!only || this.o.breaks === 'measure') throw Error('measure'); const c = this.cells.find(c => c.row === r && c.col === col); if (!c || c.plain) return col;
    return {gfa: {height: c.text}, angle: c.angle || 0, flags: {Efa: !!c.wrap, bwd: !!c.vertical, dWg: () => c.merged ? (c.merged[1] !== c.merged[3] ? 2 : 0) | 1 : 0}} }};
"""
RUN = """
const out = CASES.map(([rows, cells, o]) => { log.length = 0; const s = new k(rows, cells, o || {}); s.sSe(0, 20);
  const fit = Object.fromEntries(Object.entries(s.data).map(([r, w]) => [r, [w.px, !!w.custom, !!w.hidden]]));
  return {fit, log: log.slice(), flag: s.model.LEa} });
console.log(JSON.stringify(out));
"""


def cell(row, text, col=1, merged=True, **more):
    return {'row': row, 'col': col, 'text': text, 'wrap': True, 'merged': [col, row, col + 5, row] if merged is True else merged or None, **more}


class MergedRowHeight(unittest.TestCase):
    def pieces(self):
        """What the correction checks for besides the command itself: here only as text, the behaviour comes from SHEET."""
        return '/*' + '\n'.join(patch_sdkjs.FIT_RELIES_ON) + '*/'

    def run_cases(self, cases, corrected=True):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        script = COMMAND
        if corrected:
            script, state = patch_sdkjs.merged_row_height(COMMAND + self.pieces())
            self.assertEqual(state, 'patched')
        whole = SHEET + script + RUN.replace('CASES', json.dumps(cases))
        done = subprocess.run([node, '-'], input=whole, capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_merged_wrapped_text_gets_its_whole_height_in_one_undo_step(self):
        case = [[{'2': {'px': 90, 'custom': True}}, [cell(2, 100)]]]
        self.assertEqual(self.run_cases(case, corrected=False)[0]['fit']['2'], [20, False, False])     # the fault
        after = self.run_cases(case)[0]
        self.assertEqual(after['fit']['2'], [100, True, False])                                       # kept as set by hand
        self.assertEqual(after['log'], ['point', 'start', 'row 2', 'end'])
        self.assertFalse(after['flag'])

    def test_other_rows_are_fitted_as_before(self):
        rows = {'3': {'px': 90, 'custom': True}, '4': {'px': 20}, '5': {'px': 20}}
        after = self.run_cases([[rows, [cell(3, 40, merged=False), cell(4, 20), cell(5, 100), cell(5, 140, col=8, merged=False)]]])[0]
        self.assertEqual(after['fit']['3'], [40, False, False])
        self.assertEqual(after['fit']['4'], [20, False, False])          # one line fits already: nothing is fixed
        self.assertEqual(after['fit']['5'], [140, False, False])         # a taller cell beside it: as before
        plain = [[{'3': {'px': 90}}, [cell(3, 40, merged=False)]]]
        self.assertEqual(self.run_cases(plain), self.run_cases(plain, corrected=False))     # no such cell: the old way, step for step

    def test_what_stays_as_it_is(self):
        cases = [[{'2': {'px': 20, 'hidden': True}}, [cell(2, 100)]],                                   # hidden row
                 [{'2': {'px': 20}}, [cell(2, 100, angle=45)]], [{'2': {'px': 20}}, [cell(2, 100, vertical=True)]],   # turned
                 [{'2': {'px': 20}}, [cell(2, 100, merged=[1, 2, 6, 3])]],                              # merged over two rows
                 [{'2': {'px': 20}}, [cell(2, 20, wrap=False)]], [{'2': {'px': 20}}, [cell(2, 20, plain=True)]]]
        for number, after in enumerate(self.run_cases(cases)):
            with self.subTest(number):
                self.assertNotIn('row 2', after['log'])
                self.assertFalse(after['fit']['2'][1])
                self.assertEqual(after['fit']['2'][2], number == 0)

    def test_a_row_that_was_never_on_the_screen(self):
        after = self.run_cases([[{}, [cell(9, 100), cell(9, 130, col=8, merged=False)], {'loaded': 5}]])[0]
        self.assertEqual(after['fit']['9'], [130, True, False])

    def test_nobody_gets_around_a_lock(self):
        one = [{'2': {'px': 20}}, [cell(2, 100)]]
        for after in self.run_cases([one + [{'locked': True}], one + [{'others': True}], one + [{'busy': True}]]):
            self.assertEqual(after['fit']['2'], [20, False, False])
        view = self.run_cases([one + [{'view': True}]])[0]['log']
        self.assertEqual((view[0], view[-1]), ('off', 'on'))              # looking only: no undo step, nothing for others

    def test_an_error_in_our_part_leaves_the_editors_command_whole(self):
        one = [{'2': {'px': 90, 'custom': True}}, [cell(2, 100)]]
        for after in self.run_cases([one + [{'breaks': 'measure'}], one + [{'breaks': 'keep'}]]):
            self.assertEqual(after['fit']['2'], [20, False, False])          # fitted as ONLYOFFICE does
            self.assertEqual(after['log'], ['point', 'start', 'end'])        # the undo step is closed
            self.assertFalse(after['flag'])

    def test_the_height_stops_at_the_editors_limit(self):
        self.assertEqual(self.run_cases([[{}, [cell(2, 9000)]]])[0]['fit']['2'][0], 545)

    def test_applied_once_and_alone(self):
        new, states = patch_sdkjs.corrected(COMMAND + self.pieces())
        self.assertEqual(states['merged-row-height'], 'patched')
        self.assertEqual((states['date-filter'], states['india-date-list']), ('unknown', 'unknown'))
        again, states = patch_sdkjs.corrected(new)
        self.assertEqual((again, states['merged-row-height']), (new, 'already'))

    def test_a_changed_build_keeps_its_own_command_and_the_other_corrections(self):
        text = COMMAND + self.pieces()
        changed = [COMMAND, text + COMMAND, text.replace('N.model.Iwk(J,V)', 'N.model.Iwk(J,V,1)')]
        changed += [text.replace(piece, '') for piece in patch_sdkjs.FIT_RELIES_ON]
        for other in changed:
            new, states = patch_sdkjs.corrected(other + FAULT)
            self.assertEqual((states['merged-row-height'], states['date-filter']), ('unknown', 'patched'))
            self.assertNotIn('ufRows', new)
        self.assertEqual(patch_sdkjs.REGISTER['merged-row-height'], 'OFFICE-14')


# The statements of 10.0.0 build 169 the corrections touch, word for word, around a small sheet and view that answer as the editor's do.
# The whole functions run in the real editor: integrations/onlyoffice/filter_trial.py, on GitHub.
VIEWS = (
    # applyAutoFilter: D.AGa is the number of the view a repeated change belongs to; none: the view that is active
    'const k=(function(b){return{Edc:function(D,S,wa){var Pa=this.Ja,ta=S,oa={},ma=null,jb;var za=Pa.ZJ,Ka=!1,Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null;ma=(Ua=Pa.D6a(za))?Ua.name:null;var fb=null!==za&&ma===Ga;this.active=fb;var Na,U;'
    'if(null!==za&&!Ka||Ga){'
    'if(jb=Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))if(U=jb.clone(),Na=jb.M0e(ta.FH,!0)){var ab=Na.index;Na=Na.filter;Na.ap()}'
    'else Na=new column1,Na.FH=ta.FH,za=new f,za.mka=Na.FH,za.filter=Na,jb.wB.push(za)}else return"in Default";'
    'wa=Na.mMg(D);wa&&jb&&ab!==b&&jb.wB[ab]&&(!1!==jb.wB[ab].filter.bY?jb.wB.splice(ab,1):jb.wB[ab].filter.ap());return Na.FH}}})();'
    'function d(){this.wB=[];this.wNa=null;this.cCa=this.Vp=this.bd=null}window.Asc.CT_NsvFilter=window.Asc.ILf=d;'
    'd.prototype.F_=function(q){var r=null;if(null!=this.cCa){if(0!==this.cCa){if(r=q[this.cCa])this.Vp=r.Cp}else this.Vp="0";this.cCa=null}return r};'
    'd.prototype.M0e=function(q,r){for(var t=0;t<this.wB.length;++t)if(this.wB[t].filter&&this.wB[t].filter.FH===q)return r?{filter:this.wB[t].filter,index:t}:this.wB[t].filter;return null};'
    'd.prototype.Me=function(q){if(q&&(q.XN()?(this.bd=q.zb,this.Vp="0"):(this.bd=q.zb,this.Vp=q.Cp,q=q.gf),q&&q.zn))this.wB=q.zn.slice()};'
    'd.prototype.clone=function(q){var r=new d,t;if(this.wB)for(t=0;t<this.wB.length;++t)r.wB[t]=this.wB[t];'
    'if(this.wNa)for(t=0;t<this.wNa.length;++t)r.wNa[t]=this.wNa[t].clone();return r};'
    'function b(){this.vT=[]}window.Asc.fxb=b;b.prototype.Sc=function(){return this.Xa};b.prototype.Ohe=function(q){this.ws=q};'
    'b.prototype.F_=function(q,r){for(var t=0;t<this.vT.length;++t)this.vT[t].F_(q);this.ws||this.Ohe(r)};'
    'b.prototype.nQd=function(q){var r=new d;r.Me(q);this.vT.push(r)};'
    'b.prototype.P_d=function(q){if(!this.vT)return null;q||(q="0");for(var r=0;r<this.vT.length;r++)if(this.vT[r].Vp===q)return this.vT[r];return null};'
    'function Y(){}Y.prototype.D6a=function(I){var x=this.SQ;if(x)for(var H=0;H<x.length;H++)if(I===x[H].Sc())return x[H];return null};'
    'Y.prototype.zOj=function(I){var x=this.SQ;if(x)for(var H=0;H<x.length;H++)if(I===x[H].name)return x[H].Xa;return null};'
    'Y.prototype.rfb=function(I,x,H){x=H?H:x?this.zOj(x):this.ZJ;if(null!==x)return Asc.fxb.prototype.P_d?(x=this.D6a(x))?x.P_d(I):null:null};'
    'Y.prototype.pQj=function(I){return(I=this.rfb(I))&&I.wB?I.wB:null};'
    'Y.prototype.F_=function(I,x,H,R,va,La){var Wa=this;this.SQ.forEach(function(lb){lb.F_(x,Wa)});};'
    'Y.prototype.dYe=function(I,x){var H=this.SQ;if(H&&I)for(var R=0,va=0;va<I.length;va++)if(I[va]){H.splice(H.findIndex(v=>v.name===I[va].name)-R,1);R++}};'
    'function back(pa,Q,Ha){var A;switch(1){case 1:(A=pa.D6a(Q.Jib))&&Ha&&A.vT.push(Q.from)}}'
    'function column(Na,U,jb){Na=Na.P_d("Data");Na.wB&&Na.wB.length&&U(Na.wB,!0,jb)}'
    '/*this.id=AscCommon.Oia();this.gCc=this.mR=this.ws=null;this.Xa=AscCommon.Cl.Nx() case 0:this.name=q.kc();break;case 1:this.id= '
    'Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null, Cb.SQ=vb.AGa; kf.AGa=vb.SQ;*/')
VIEWS_FIRST = """const window = {Asc: {}}, Asc = window.Asc;
function f() { this.filter = null } function column1() { this.ap = () => {}; this.mMg = D => !!D.all }
"""
VIEWS_RUN = """
const table = {Cp: 'Data', zb: 'A2:F9', XN: () => false, gf: {zn: ['a filter of the Default view']}}, S = {filter: table, FH: 1};
const held = n => ({filter: Object.assign(new column1, {FH: n})}), none = () => ({filter: null});
const view = (id, name, ...known) => Object.assign(new b, {Xa: id, name, vT: known.map(n => Object.assign(new d, Array.isArray(n) ? {Vp: n[0], wB: n[1]} : {Vp: n}))});
const tried = g => { try { return g() } catch (e) { return 'threw' } };
const sheet = (active, ...views) => k.Ja = Object.assign(new Y, {ZJ: active, SQ: views, $e: [table], gf: null});
const look = s => s.SQ.map(v => v.name + ': ' + v.vT.map(e => e.Vp + ' ' + e.wB.length).join(', '));
const out = {}; let s;
s = sheet(1, view(1, 'mine'), view(2, 'theirs', 'Data'));
out.mine = tried(() => k.Edc({}, S)); out.mineAfter = look(s); out.again = tried(() => k.Edc({}, S)); out.againAfter = look(s);
s = sheet(null, view(1, 'mine'), view(2, 'theirs', 'Data'));                        // a change made again at saving: no view is active
out.replayed = tried(() => k.Edc({AGa: 1}, S)); out.replayedAfter = look(s);
s = sheet(1, view(1, 'mine', 'Data')); out.all = tried(() => k.Edc({all: true}, S)); out.allAfter = look(s);       // OK with everything ticked
s = sheet(1, view(1, 'mine', ['Data', [none(), held(2), none()]]));
out.inside = tried(() => s.pQj('Data').map(e => e.filter.FH)); out.insideAfter = look(s);
s = sheet(1, view(1, 'mine')); out.gone = s.rfb('Another') || null; out.goneAfter = look(s);                      // no such table
const seen = []; out.column = tried(() => { column(view(1, 'mine'), () => seen.push('none')); column(view(1, 'x', ['Data', [held(1)]]), () => seen.push('moved')); return seen });
const rules = Object.assign(new d, {wNa: [{clone: () => 'rule'}]}); out.rules = tried(() => rules.clone().wNa); out.norules = new d().clone().wNa;
// what a file holds at the opening: entries by the table's number; 7 is gone, 0 is a range the sheet has no longer
const stored = (...n) => n.map(i => Object.assign(new d, {cCa: i, wB: [none(), held(i)]}));
s = sheet(null, view(1, 'Private - A'), view(2, 'View1'), view(3, 'Private - B')); s.SQ.forEach(v => v.vT = stored(5, 7, 0));
const five = {5: table}; s.F_(null, five); out.opened = look(s); out.numbers = s.SQ.map(v => v.Xa);
out.late = tried(() => k.Edc({AGa: 3}, S));                                            // a change recorded before the correction was in
out.lateAfter = look(s); s.SQ.push(view(8, 'Private - B', 'Data')); s.ZJ = 8;         // the person is in the new view of that name
tried(() => k.Edc({AGa: 3}, S)); out.lateActive = k.active; tried(() => k.Edc({AGa: 8}, S)); out.ownActive = k.active; s.ZJ = null; s.SQ.pop(); s.SQ.push(view(9, 'Private - B', 'Data')); out.lateAgain = tried(() => k.Edc({AGa: 3}, S)); s.dYe([s.D6a(3)]); out.lateDeleted = look(s);
s = sheet(null, view(1, 'View1')); s.gf = {zb: 'A1:C9', XN: () => true}; s.SQ[0].vT = stored(0); s.F_(null, {}); out.range = look(s);
s = sheet(null); s.F_(null, {}); out.noviews = look(s);
s = sheet(1, view(1, 'mine', ['Data', [held(4)]])); s.SQ[0].nQd(table); out.buttons = look(s);
back(s, {Jib: 1, from: Object.assign(new d, {Vp: 'Data', wB: [held(1), held(2)]})}, true); out.back = look(s);
console.log(JSON.stringify(out));
"""


def node(text):
    program = shutil.which('node')
    if not program:
        raise unittest.SkipTest('node is not installed')
    done = subprocess.run([program, '-'], input=text, capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class OneCheckForEveryView(unittest.TestCase):
    def answers(self, *corrections):
        text = VIEWS
        for correct in corrections:
            text, state = correct(text)
            self.assertEqual(state, 'patched')
        return node(VIEWS_FIRST + text + VIEWS_RUN)

    def test_the_faults(self):
        seen = self.answers()
        self.assertEqual([seen[x] for x in ('mine', 'replayed', 'inside', 'column', 'rules')], ['threw'] * 5)
        self.assertEqual(seen['allAfter'], ['mine: Data 1'])          # OK with everything ticked left a column with nothing in it
        self.assertEqual(seen['opened'], ['Private - A: Data 2, null 2, 0 2', 'View1: Data 2, null 2, 0 2', 'Private - B: Data 2, null 2, 0 2'])
        self.assertEqual(seen['buttons'], ['mine: Data 1, Data 1'])

    def test_the_check(self):
        seen = self.answers(patch_sdkjs.view_without_entry)
        self.assertEqual((seen['mine'], seen['mineAfter'], seen['againAfter'][1]), (1, ['mine: Data 1', 'theirs: Data 0'], 'theirs: Data 0'))
        self.assertEqual((seen['again'], seen['againAfter'][0]), (1, 'mine: Data 1'))              # made once, with this filter only
        self.assertEqual((seen['replayed'], seen['replayedAfter']), (1, ['mine: Data 1', 'theirs: Data 0']))     # the server, the same view
        self.assertEqual((seen['all'], seen['allAfter']), (1, ['mine: Data 0']))
        self.assertEqual((seen['inside'], seen['insideAfter']), ([2], ['mine: Data 1']))
        self.assertEqual((seen['gone'], seen['goneAfter']), (None, ['mine: ']))
        self.assertEqual((seen['column'], seen['rules'], seen['norules']), (['moved'], ['rule'], None))
        self.assertEqual(seen['opened'], ['Private - A: Data 1', 'View1: Data 1', 'Private - B: Data 1'])
        self.assertEqual(seen['range'], ['View1: 0 1'])
        self.assertEqual((seen['buttons'], seen['back']), (['mine: Data 1'], ['mine: Data 2']))

    def test_start_clean(self):
        seen = self.answers(patch_sdkjs.view_without_entry, patch_sdkjs.start_clean)
        self.assertEqual((seen['opened'], seen['numbers']), (['View1: Data 1'], [2]))       # the others keep their numbers
        self.assertEqual((seen['late'], seen['lateAfter']), (1, ['View1: Data 1']))             # not into Default, not into another view
        self.assertEqual((seen['lateAgain'], seen['lateDeleted']), (1, ['View1: Data 1', 'Private - B: Data 0']))      # nor into a new one of that name
        self.assertEqual((seen['lateActive'], seen['ownActive']), (False, True))              # hides no row in the new view of that name
        self.assertEqual((seen['noviews'], seen['mineAfter']), ([], ['mine: Data 1', 'theirs: Data 0']))
        self.assertEqual((seen['replayed'], seen['replayedAfter']), (1, ['mine: Data 1', 'theirs: Data 0']))

    def test_start_clean_alone(self):
        self.assertEqual(self.answers(patch_sdkjs.start_clean)['numbers'], [2])

    def test_the_page_uses_the_same_name(self):
        page = (Path(patch_sdkjs.__file__).with_name('editor-wopi.ejs')).read_text(encoding='utf-8')
        self.assertIn("var name = '%s' + (" % patch_sdkjs.OWN_VIEW, page)


WORDS = ('jb.prototype.xh=function(L){if(null!=this.cva){L.Ha(!0);var Fa=0;for(Eb in this.cva)Fa++;L.Ya(Fa);for(Eb in this.cva)L.Ya(Eb)}else L.Ha(!1);var Eb};'
         'jb.prototype.Eh=function(L){var Fa;if(L.Ra()){var Eb=L.fb();for(Fa=0;Fa<Eb;++Fa)this.cva[L.fb()]=!0}};'
         '/*this.Ya=function(Ka){this.HS(4); q.Ub(this.name);q.Ub(this.id)} this.name=q.kc();this.id=q.kc()}*/')
WORDS_RUN = """function jb() { this.cva = {} }
const W = WORDS_NOW, old = WORDS_OLD;
const make = code => { const jb = function () { this.cva = {} }; eval(code); return jb };
const Now = make(W), Old = make(old);
const stream = () => { const a = []; return {a, Ha: x => a.push(x), Ya: x => a.push(x | 0), Ub: x => a.push(String(x)), Ra: () => a.shift(), fb: () => a.shift(), kc: () => a.shift()} };
const trip = (Write, Read, ...words) => { const s = stream(), w = new Write, r = new Read; words.forEach(x => w.cva[x] = true); w.xh(s); s.Ya(77); r.Eh(s); return [Object.keys(r.cva), s.a] };
console.log(JSON.stringify({old: trip(Old, Old, 'khaki', 'khan'), now: trip(Now, Now, 'khaki', 'khan', '10.5', ''), none: trip(Now, Now), before: trip(Old, Now, '2024', '7')}));
"""


class WordsOfAFilter(unittest.TestCase):
    def test_words_stay_words_and_an_old_record_is_still_read(self):
        new, state = patch_sdkjs.filter_words(WORDS)
        self.assertEqual(state, 'patched')
        seen = node(WORDS_RUN.replace('WORDS_NOW', json.dumps(new)).replace('WORDS_OLD', json.dumps(WORDS)))
        self.assertEqual(seen['old'], [['0'], [77]])                     # the fault
        self.assertEqual(seen['now'], [['khaki', 'khan', '10.5', ''], [77]])
        self.assertEqual((seen['none'], seen['before']), ([[], [77]], [['7', '2024'], [77]]))


REDRAW = 'g.prototype.resize=function(){if(this.yJe())return"drawn";return"not yet"};/*a.AscCommonExcel.YW=Bc; Bc.Umc.font.c this.Rb.lX&&!this.model.Wu*/'


class RedrawWhileLoading(unittest.TestCase):
    def test_only_an_empty_document_is_left_out(self):
        new, state = patch_sdkjs.redraw_while_loading(REDRAW)
        self.assertEqual(state, 'patched')
        seen = node('function g(l){this.Rb={lX:l};this.yJe=()=>true}const AscCommonExcel={YW:{Umc:{font:null}}};' + new
                    + 'const a=[new g(false).resize()||null,new g(true).resize()];AscCommonExcel.YW.Umc.font={};a.push(new g(false).resize());console.log(JSON.stringify(a))')
        self.assertEqual(seen, [None, 'drawn', 'drawn'])


# Short pieces of the editor, joined so that they run: rows with their marks, two tables, the filter put there, a change from a view.
LEFT = ('q.prototype={constructor:q,wza:function(D,S,wa,Pa,la,ja){var ka=this.Ja,x=1;return"on"},'
        'Edc:function(D){var Pa=this.Ja,ta={filter:Pa.$e[0]},oa=ta.filter.gf;if(null!==ta.filter){var za=Pa.ZJ,ok=1;'
        'oa||(oa=ta.filter.wza());var jb;return"done"}return"left out"},fj:function(D,S){k.bu();this.Qhb=S.Qhb;switch(D){case 1:}},'
        'Fdd:function(D,S,wa,Pa){function la(za){return za}return this.Ja.$e.some(function(t){return t.gf&&D>=t.zb.r1&&D<=t.zb.r2})}};'
        'var AscCH={B2g:7,N6e:15},k={n:0,bu:function(){k.n++}};function q(Ja){this.Ja=Ja}'
        'function keys(){var J=this.model,V=this.model.getSelection().Zg,sa={mka:0,id:null},N=J.gf;return N?"range":"table"}'
        'function mouse(ha,ba){var da=null;ha.gf&&ha.gf.zb&&ba(ha.gf,null);if(ha.$e&&ha.$e.length&&!da)for(var i=0;i<ha.$e.length;i++)ba(ha.$e[i],i)}'
        '/*' + '\n'.join(patch_sdkjs.LEFT_RELIES_ON) + '*/')


class LeftBehind(unittest.TestCase):
    def test_only_marks_that_do_not_count_go(self):
        new, state = patch_sdkjs.filter_leftovers(LEFT)
        self.assertEqual(state, 'patched')
        seen = node(new + '''
          function sheet(){const rows=[...Array(9).keys()].map(i=>({index:i,flags:i?64|2:0,zS(h,own){own&&!h&&(this.flags&=~64)}}));
            const one={Cp:"One",zb:{r1:0,r2:4},gf:null,wza(){return this.gf={zb:this.zb}}},two={Cp:"Two",zb:{r1:5,r2:8},gf:{}};
            return {ZJ:7,gf:null,$e:[one,two],Eo:9,rows,r4a(i,f){f(rows[i]||null)},D6a:n=>n===7?{}:null}}
          const own=s=>s.rows.filter(r=>r.flags&64).map(r=>r.index), other=s=>s.rows.filter(r=>r.flags&2).length, out=[];
          let s=sheet();new q(s).wza();out.push(own(s),other(s));             // the second table has its filter: rows hidden there, by hand too, stay
          s=sheet();s.$e[0].gf={};new q(s).wza();out.push(own(s));            // filters over all of them
          s=sheet();out.push(new q(s).Edc({AGa:7}),own(s));                   // a colleague's filter puts the table's filter back
          s=sheet();out.push(new q(s).Edc({AGa:8}),s.$e[0].gf,new q(s).Edc({}));   // a view that is gone; no view at all
          for(const [what,iwb] of [[7,8],[15,8],[7,7],[7,null],[1,8]]){k.n=0;new q(s).fj(what,{iwb,Qhb:1});out.push(k.n)}  // a filter taken away: the same; buttons on: not
          console.log(JSON.stringify(out))''')
        self.assertEqual(seen, [[5, 6, 7, 8], 8, [1, 2, 3, 4, 5, 6, 7, 8], 'done', [5, 6, 7, 8], 'left out', None, 'done', 0, 0, 1, 1, 1])

    def test_the_table_goes_before_a_range_that_lies_over_it(self):
        new = patch_sdkjs.filter_leftovers(LEFT)[0]
        seen = node(new + '''
          const at=(gf,r1)=>keys.call({model:{getSelection:()=>({Zg:{Fa:1}}),gf:{},Vf:{eid:()=>gf===undefined?null:{table:{gf:gf&&{zb:{r1}}}}}}});
          const hit=[];mouse({gf:{zb:1},$e:[{zb:2}]},(m,k)=>hit.push(k));
          console.log(JSON.stringify([at({},1),at(null,1),at({},0),at(undefined),hit]))''')
        self.assertEqual(seen, ['table', 'range', 'range', 'range', [None, 0]])


# ONLYOFFICE's own pieces: the reader, the writer, the two questions and the ribbon's switch.
HEADING = ('function read(jc,n){var Ma={LK:3,TK:4},Vb={LK:null,TK:null};({r(){Ma.LK==jc?Vb.LK=this.stream.Ue():Ma.TK==jc?Vb.TK=this.stream.Ue():0}'
           ',stream:{Ue:()=>n}}).r();return Vb}'
           'function ma(LK){this.LK=LK;this.TK=null;this.zb={ka:0,r1:1,sa:5,r2:29}}var Range=function(a,b,c,d){return[a,b,c,d]};'
           'ma.prototype.PLa=function(){return Range(this.zb.ka,null===this.LK?this.zb.r1+1:this.zb.r1,this.zb.sa,this.zb.r2)};'
           'ma.prototype.bTa=function(){return null===this.LK||0<this.LK};'
           'function tick(za){za.LK=null===za.LK?0:null;return za.LK}'
           'function write(Kb){var out=[],Ma={LK:3};({qa:{ta:(k,f)=>f()},w(){null!=Kb.LK&&this.qa.ta(Ma.LK,function(){out.push(Kb.LK)})}}).w();return out}')


class TableHeading(unittest.TestCase):
    ASK = """
      console.log(JSON.stringify([0,1,2].map(n=>{const t=new ma(read(3,n).LK);return[t.LK,t.bTa(),t.PLa()[1],write(t),tick(t)]}).concat([read(4,1)])))"""

    def test_a_spelled_out_heading_row_is_a_heading_row_everywhere(self):
        self.assertEqual(node(patch_sdkjs.table_heading(HEADING)[0] + self.ASK), [
            [0, False, 1, [0], None],                    # no headings: as before, also in the saved file
            [None, True, 2, [], 0], [None, True, 2, [], 0],     # headings: the rows begin below them, the ribbon's switch takes them away
            {'LK': None, 'TK': 1}])                      # the total row is not touched

    def test_the_fault_in_their_own_script(self):
        self.assertEqual(node(HEADING + self.ASK)[1], [1, True, 1, [1], None])      # headings, yet the rows to sort begin with them


RENAME = ('function names(){}names.prototype={gra:function(D){return this.Ja.$e.find(t=>t.Cp.toLowerCase()===D.toLowerCase())},Jga(){},'
          'NUd:function(D,S){var wa=this.gra(D),Pa=this.Ja;if(!wa||S&&S.toLowerCase()!==D.toLowerCase()&&Pa.Aa.Ve.Dha(S,null))return!1;var la=wa.clone(null);'
          'k.bf();wa.jVe(S);Pa.tVe(la.Cp,S);return!0}};'
          '/*ma.prototype.jVe=function(L){this.Cp=L} if(this.vT[r].Vp===q)return this.vT[r] Y.prototype.D6a=function(I){var x=this.SQ;*/')


class TableRenamed(unittest.TestCase):
    ASK = """const k={bf(){}},table=n=>({Cp:n,clone(){return table(this.Cp)},jVe(L){this.Cp=L}});
      const ask=(tables,views,gone,from,to,taken)=>{const it=new names();it.Ja={$e:tables.map(table),SQ:views.map(v=>({vT:v&&v.map(Vp=>({Vp}))})),
          Aa:{Ve:{Dha:()=>taken}},tVe(){}};if(gone)it.Ja.ufGone=gone.map(v=>({vT:v.map(Vp=>({Vp}))}));
        const said=it.NUd(from,to),n=v=>v.vT&&v.vT.map(f=>f.Vp);return[said,it.Ja.$e.map(t=>t.Cp),it.Ja.SQ.map(n),(it.Ja.ufGone||[]).map(n)]};
      console.log(JSON.stringify([
        ask(['Data','Other'],[['0','Data','Other'],['Data'],[],null],[['Data']],'Data','Data2'),
        ask(['Data2'],[['Data2','Data']],null,'Data2','Data'),
        ask(['Data'],[['Data']],null,'data','DATA'),
        ask(['Data','Other'],[['Data','Other']],null,'Data','Other',{}),
        ask(['Data','Other'],[['Data','Other']],null,'Data','Other'),
        ask(['Data'],[['Data']],null,'Data','Data')]))"""

    def test_every_view_goes_along_and_no_other_table_loses_its_entry(self):
        self.assertEqual(node(patch_sdkjs.table_renamed(RENAME)[0] + self.ASK), [
            [True, ['Data2', 'Other'], [['0', 'Data2', 'Other'], ['Data2'], [], None], [['Data2']]],      # those kept aside too
            [True, ['Data'], [['Data']], []],                           # back to the old name: one entry, the one with the filter
            [True, ['DATA'], [['DATA']], []],                           # only small letters made large
            [False, ['Data', 'Other'], [['Data', 'Other']], []],        # the name is taken: refused by ONLYOFFICE, nothing happens
            [True, ['Other', 'Other'], [['Data', 'Other']], []],        # not refused although a table has it: that one's entry stays
            [True, ['Data'], [['Data']], []]])

    def test_the_fault_in_their_own_script(self):
        self.assertEqual(node(RENAME + self.ASK)[0][2], [['0', 'Data', 'Other'], ['Data'], [], None])


class AllOrNone(unittest.TestCase):
    EACH = (('view-without-entry', 'OFFICE-15', VIEWS, patch_sdkjs.VIEW_CHANGES, patch_sdkjs.VIEW_RELIES_ON),
            ('start-clean', 'OFFICE-16', VIEWS, patch_sdkjs.CLEAN_CHANGES, patch_sdkjs.CLEAN_RELIES_ON),
            ('filter-words', 'OFFICE-17', WORDS, patch_sdkjs.WORDS_CHANGES, patch_sdkjs.WORDS_RELIES_ON),
            ('redraw-while-loading', 'OFFICE-18', REDRAW, patch_sdkjs.REDRAW_CHANGES, patch_sdkjs.REDRAW_RELIES_ON),
            ('filter-leftovers', 'OFFICE-19', LEFT, patch_sdkjs.LEFT_CHANGES, patch_sdkjs.LEFT_RELIES_ON),
            ('table-heading', 'OFFICE-20', HEADING, patch_sdkjs.HEADING_CHANGES, patch_sdkjs.HEADING_RELIES_ON),
            ('table-renamed', 'OFFICE-21', RENAME, patch_sdkjs.RENAME_CHANGES, patch_sdkjs.RENAME_RELIES_ON))

    def test_each_is_whole_or_left_out_and_made_once(self):
        for name, entry, text, changes, relies_on in self.EACH:
            with self.subTest(name):
                new, states = patch_sdkjs.corrected(text + FAULT)
                self.assertEqual((states[name], states['date-filter'], states['merged-row-height']), ('patched', 'patched', 'unknown'))
                again, states = patch_sdkjs.corrected(new)
                self.assertEqual((again, states[name]), (new, 'already'))
                self.assertEqual(patch_sdkjs.REGISTER[name], entry)
                for piece in [old for old, _ in changes] + list(relies_on):
                    self.assertEqual(patch_sdkjs.all_or_none(text.replace(piece, ''), changes, relies_on), (text.replace(piece, ''), 'unknown'), piece)
                for old, _ in changes:
                    self.assertEqual(patch_sdkjs.all_or_none(text + '/*' + old + '*/', changes, relies_on)[1], 'unknown')     # found twice

    def test_a_build_that_does_not_fit_is_said_and_ends_with_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'sdkjs/cell/sdk-all.js'
            script.parent.mkdir(parents=True)
            text = RunningEditor.TEXT.replace('build:169', 'build:170')
            script.write_text(text, encoding='utf-8')
            done = subprocess.run([sys.executable, patch_sdkjs.__file__], env={**os.environ, 'ONLYOFFICE_ROOT': folder}, capture_output=True, text=True, timeout=60)
            self.assertEqual(script.read_text(encoding='utf-8'), text)                      # every piece fits, yet nothing changes
            self.assertEqual(patch_sdkjs.missing(script), ['all of them: another editor build, not Version: 10.0.0 (build:169)'])
        self.assertEqual(done.returncode, 1)                          # the trial on GitHub stops here
        for name, entry, *_ in self.EACH:
            self.assertIn(f'{name} correction NOT applied: this editor build is different (register {entry})', done.stderr)


class RunningEditor(unittest.TestCase):
    TEXT = '/* ' + patch_sdkjs.BUILD + ' */' + FAULT + TIMES + INDIA + COMMAND + '/*' + '\n'.join(patch_sdkjs.FIT_RELIES_ON) + '*/' + VIEWS + WORDS + REDRAW + LEFT + HEADING + RENAME

    def run_it(self, folder, *more):
        x2t = Path(folder) / 'server/FileConverter/bin/x2t'
        x2t.parent.mkdir(parents=True, exist_ok=True)
        x2t.write_text('#!/bin/sh\necho made >> "$0.runs"\n', encoding='utf-8', newline='\n')
        x2t.chmod(0o755)
        return subprocess.run([sys.executable, patch_sdkjs.__file__, *more], env={**os.environ, 'ONLYOFFICE_ROOT': str(folder)},
                              capture_output=True, text=True, timeout=60)

    @unittest.skipIf(sys.platform == 'win32', 'the stand-in for x2t is a shell script')
    def test_check_writes_nothing_and_names_what_is_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'sdkjs/cell/sdk-all.js'
            script.parent.mkdir(parents=True)
            script.write_text(self.TEXT, encoding='utf-8')
            packed = script.with_name('sdk-all.js.gz')
            packed.write_bytes(gzip.compress(script.read_bytes()))
            before = json.loads(self.run_it(folder, '--check').stdout)
            self.assertEqual(before, [f'{name} (register {entry})' for name, entry in patch_sdkjs.REGISTER.items()])
            self.assertEqual(script.read_text(encoding='utf-8'), self.TEXT)
            script.with_suffix('.cache').write_text('of the old text')
            done = self.run_it(folder)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertFalse(script.with_suffix('.cache').exists())
            self.assertEqual(sorted(p.name for p in script.parent.iterdir()), ['sdk-all.js', 'sdk-all.js.gz'])      # no half file left
            self.assertEqual(json.loads(self.run_it(folder, '--check').stdout), [])
            self.run_it(folder)                                      # the cache was never made (stopped before): made at the next start
            self.assertEqual((Path(folder) / 'server/FileConverter/bin/x2t.runs').read_text().count('made'), 2)
            packed.chmod(0o644)
            packed.write_bytes(gzip.compress(b'old'))
            self.assertEqual(json.loads(self.run_it(folder, '--check').stdout), ['the browsers get an older script (register OFFICE-11)'])


if __name__ == '__main__':
    unittest.main()
