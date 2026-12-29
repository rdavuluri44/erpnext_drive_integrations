"""P61, register OFFICE-8: the one-statement correction of ONLYOFFICE's date-filter fault; register OFFICE-11: India
dates dd-mmm-yy; register OFFICE-14: "Auto fit row height" for merged, wrapped cells; register OFFICE-15: a filter in a
sheet view that does not know the table."""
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
                                                                  'merged-row-height': 'unknown', 'view-without-entry': 'unknown'}))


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


# The statements of 10.0.0 build 169 the correction touches, word for word, around a small sheet and view that answer as the
# editor's do. The whole function runs in the real editor: integrations/onlyoffice/filter_trial.py, on GitHub.
VIEWS = (
    'const k={Edc:function(D,S,wa){var Pa=this.Ja,ta=S,oa={},ma=null;var za=Pa.ZJ,Ua=Pa.D6a(D.AGa),Ga=Ua?Ua.name:null,Na,U,jb;'
    'if(jb=Ga&&Ga!==ma?Pa.rfb(ta.filter.Cp,Ga):Pa.rfb(ta.filter.Cp))if(U=jb.clone(),Na=null){}else Na={FH:1},jb.wB.push(Na);'
    'return Na.FH}};'
    'function d(){this.wB=[];this.wNa=null}window.Asc.CT_NsvFilter=window.Asc.ILf=d;'
    'd.prototype.Me=function(q){if(q&&(q.XN()?(this.bd=q.zb,this.Vp="0"):(this.bd=q.zb,this.Vp=q.Cp,q=q.gf),q&&q.zn))this.wB=q.zn.slice()};'
    'd.prototype.clone=function(q){var r=new d,t;if(this.wB)for(t=0;t<this.wB.length;++t)r.wB[t]=this.wB[t];'
    'if(this.wNa)for(t=0;t<this.wNa.length;++t)r.wNa[t]=this.wNa[t].clone();return r};'
    'function b(){}b.prototype.P_d=function(q){if(!this.vT)return null;q||(q="0");for(var r=0;r<this.vT.length;r++)if(this.vT[r].Vp===q)return this.vT[r];return null};'
    'function Y(){}Y.prototype.D6a=function(I){var x=this.SQ;for(var H=0;H<x.length;H++)if(I===x[H].Xa)return x[H];return null};'
    'Y.prototype.rfb=function(I,x,H){x=x?this.SQ.filter(v=>v.name===x)[0].Xa:this.ZJ;return this.D6a(x).P_d(I)};'
    'function column(Na,U,jb){Na=Na.P_d("Data");Na.wB&&Na.wB.length&&U(Na.wB,!0,jb)}')
VIEWS_RUN = """
const table = {Cp: 'Data', zb: 'A2:F9', XN: () => false, gf: {zn: ['a filter of the Default view']}};
const view = (id, name, ...known) => Object.assign(new b, {Xa: id, name, vT: known.map(n => Object.assign(new d, {Vp: n, wB: []}))});
const tried = f => { try { return f() } catch (e) { return 'threw' } };
const sheet = Object.assign(new Y, {ZJ: 1, SQ: [view(1, 'mine'), view(2, 'theirs', 'Data')]}); k.Ja = sheet;
const out = {};
out.mine = tried(() => k.Edc({}, {filter: table})); out.entry = sheet.SQ[0].vT.map(e => [e.Vp, e.bd, e.wB.length]);
out.again = tried(() => k.Edc({}, {filter: table})); out.entries = sheet.SQ[0].vT.length; out.theirs = sheet.SQ[1].vT[0].wB.length;
const server = Object.assign(new Y, {ZJ: null, SQ: [view(1, 'mine'), view(2, 'theirs', 'Data')]}); k.Ja = server;      // a change made again at saving
out.replayed = tried(() => k.Edc({AGa: 1}, {filter: table})); out.replayedInto = server.SQ.map(v => v.vT.length + ':' + v.vT[0]?.wB.length);
const seen = []; out.column = tried(() => { column(view(1, 'mine'), () => seen.push('none')); column(Object.assign(new b, {vT: [Object.assign(new d, {Vp: 'Data', wB: [1]})]}), () => seen.push('moved')); return seen });
const rules = Object.assign(new d, {wNa: [{clone: () => 'rule'}]}); out.rules = tried(() => rules.clone().wNa); out.norules = new d().clone().wNa;
console.log(JSON.stringify(out));
"""


class FilterInAViewWithoutEntry(unittest.TestCase):
    TEXT = VIEWS + '/*' + '\n'.join(patch_sdkjs.VIEW_RELIES_ON) + '*/'

    def answers(self, text):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        done = subprocess.run([node, '-'], input='const window={Asc:{}},Asc=window.Asc;' + text + VIEWS_RUN, capture_output=True, text=True,
                              encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_fault_and_its_neighbours(self):
        seen = self.answers(self.TEXT)
        self.assertEqual([seen[x] for x in ('mine', 'replayed', 'column', 'rules')], ['threw'] * 4)

    def test_corrected(self):
        new, state = patch_sdkjs.view_without_entry(self.TEXT)
        self.assertEqual(state, 'patched')
        seen = self.answers(new)
        self.assertEqual((seen['mine'], seen['again']), (1, 1))
        self.assertEqual(seen['entry'], [['Data', 'A2:F9', 1]])       # one entry, with this filter only, not Default's
        self.assertEqual((seen['entries'], seen['theirs']), (1, 0))      # made once; nobody else's view changes
        self.assertEqual((seen['replayed'], seen['replayedInto']), (1, ['1:1', '1:0']))    # the server puts it into the same view
        self.assertEqual(seen['column'], ['moved'])
        self.assertEqual((seen['rules'], seen['norules']), (['rule'], None))

    def test_all_four_or_none_and_once(self):
        new, states = patch_sdkjs.corrected(self.TEXT + FAULT)
        self.assertEqual((states['view-without-entry'], states['date-filter'], states['merged-row-height']), ('patched', 'patched', 'unknown'))
        self.assertEqual(patch_sdkjs.view_without_entry(new), (new, 'already'))
        for piece in [old for old, _ in patch_sdkjs.VIEW_CHANGES] + list(patch_sdkjs.VIEW_RELIES_ON):
            with self.subTest(piece):
                other = self.TEXT.replace(piece, '')
                self.assertEqual(patch_sdkjs.view_without_entry(other), (other, 'unknown'))
        for old, _ in patch_sdkjs.VIEW_CHANGES:
            self.assertEqual(patch_sdkjs.view_without_entry(self.TEXT + '/*' + old + '*/')[1], 'unknown')     # found twice
        self.assertEqual(patch_sdkjs.REGISTER['view-without-entry'], 'OFFICE-15')

    def test_a_build_that_does_not_fit_is_said_and_ends_with_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'sdkjs/cell/sdk-all.js'
            script.parent.mkdir(parents=True)
            script.write_text('another build', encoding='utf-8')
            done = subprocess.run([sys.executable, patch_sdkjs.__file__], env={**os.environ, 'ONLYOFFICE_ROOT': folder}, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)                          # the trial on GitHub stops here
        self.assertIn('view-without-entry correction NOT applied: this editor build is different (register OFFICE-15)', done.stderr)


class RunningEditor(unittest.TestCase):
    TEXT = FAULT + TIMES + INDIA + COMMAND + '/*' + '\n'.join(patch_sdkjs.FIT_RELIES_ON) + '*/' + FilterInAViewWithoutEntry.TEXT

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
