// Cells cut to another sheet: whatever looks at them names the new sheet, for both people and after the undo as before (P61). What is right was asked of Excel LTSC 2021
// (1 January 2027), with these cells and these cuts. An area that is cut in part shrinks in Excel; the editor leaves it as it was (the register says so): "stays".
// node cutsheet.js TREE        SHOW=1: everything that is seen
const T = require('./pages.js')(process.argv[2], ['Sheet1', 'Sheet2', 'Sheet3']);
let wrong = 0, right = 0;
const judge = (name, got, want) => {
	if (got === want) right++; else wrong++;
	if (got !== want || process.env.SHOW) console.log((got === want ? 'right ' : 'WRONG ') + name + ': ' + got + (got === want ? '' : '   right is ' + want));
};
const nothing = () => {}, CELLS = {B2: 5, B3: 7, B4: 11, B5: 13};
const FORMULAS = [[0, 'D1', 'SUM(B2:B5)'], [0, 'D2', 'SUM(B2:B3)'], [0, 'D3', 'B2']];
for (const sheet of [1, 2]) ['SUM(Sheet1!B2:B5)', 'SUM(Sheet1!B2:B3)', 'Sheet1!B2', 'SUM(Sheet1!$B$2:$B$3)', 'SUM(Whole)', 'SUM(Part)', 'One*2', 'SUM(Sheet1!B2:B3)-Sheet1!B5'].forEach((f, i) => FORMULAS.push([sheet, 'A' + (i + 1), f]));
const NAMES = {Whole: 'Sheet1!$B$2:$B$3', Part: 'Sheet1!$B$2:$B$5', One: 'Sheet1!$B$2'};
const LISTS = [[2, 'C1', 'Sheet1!$B$2:$B$3'], [2, 'C2', 'Sheet1!$B$2:$B$5'], [0, 'F1', '$B$2:$B$3']];
const chart = (p, area) => {
	const {S} = p, F = S.w.AscFormat, s = S.sheets[2], Asc = S.w.Asc, all = F.DrawingObjectsController.prototype, c = Object.create(all), o = new Asc.asc_ChartSettings();
	c.drawingObjects = Object.assign(Object.create(F.DrawingObjects.prototype), {getWorksheetModel: () => s, getWorksheet: () => ({model: s}), convertMetric: v => v / 4,
		getScrollOffset: () => ({getX: () => 0, getY: () => 0}), getContextWidth: () => 900, getContextHeight: () => 600, sendGraphicObjectProps: nothing, showDrawingObjects: nothing});
	Object.assign(c, {selectedObjects: [], selection: {}, objectsForRecalculate: {}, startRecalculate: nothing, resetSelection: nothing, selectObject: nothing, recalculate: nothing});
	c.getChartSpace = function (...options) { return this.made = all.getChartSpace.apply(this, options); };
	c.getSelectedObjectsByTypes = function () { return {charts: this.made ? [this.made] : []}; };
	o.putType(0);
	o.putStyle(2);
	o.putRange(area);
	o.putInColumns(true);
	c.addChartDrawingObject(o);
	return c.made;
};
const page = () => {
	const p = T.make(), {S} = p, [s] = S.sheets;
	for (const [cell, n] of Object.entries(CELLS)) s.getRange2(cell).setValue(String(n));
	for (const [name, ref] of Object.entries(NAMES)) S.wb.dependencyFormulas.addDefName(name, ref, null, false);
	for (const [sheet, cell, f] of FORMULAS) S.sheets[sheet].getRange2(cell).setValue('=' + f);
	for (const [sheet, cell, f] of LISTS) T.val(S, S.sheets[sheet], [cell], f);
	const rule = S.rule(S.sheets[2], 'E1', 'SUM(Sheet1!$B$2:$B$3)>10');
	const view = {StartAction: nothing, FinalizeAction: nothing, wsViews: [], model: S.wb}, soft = S.A.editor.anything;
	S.A.editor.wb = new Proxy(view, {get: (t, k) => k in t ? t[k] : soft});
	S.start();
	// as when the sheet is painted. Its text in the file is another repair's (OFFICE-28)
	p.rule = rule;
	rule.aRuleElements[0]._f = null;
	rule.aRuleElements[0].getFormula(S.sheets[2], new S.X.CConditionalFormattingFormulaParent(S.sheets[2], rule, true));
	return p;
};
const seen = p => {
	const {S} = p, o = {};
	for (const [sheet, cell] of FORMULAS) { const r = S.sheets[sheet].getRange2(cell); o[`Sheet${sheet + 1} ${cell}`] = r.getFormula().replace(/^=/, '') + ' = ' + r.getValue(); }
	for (const name of Object.keys(NAMES)) o[name] = S.wb.dependencyFormulas.getDefNameByName(name, null).ref;
	S.sheets.forEach((s, i) => ((s.dataValidations || {}).elems || []).forEach(v => { o[`list Sheet${i + 1} ${v.ranges[0].getName()}`] = String(v.formula1.text).replace(/^=/, ''); }));
	// an undo gives the rule new formulas and empties the old ones (patch 45, historyitem_CFRule_ChangeFormulaUndo), so the rule is asked each time; the new one has to listen
	S.wb.dependencyFormulas.buildDependency();
	const f = p.rule.aRuleElements[0]._f;
	o.rule = f && f.isInDependencies ? f.assemble(true) : 'listens to nothing';
	return o;
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// where Excel puts a reference, and what the editor may leave: a function of the cut
const should = (before, from, dr) => {
	const inside = r => r >= from[0] && r <= from[1], cells = {...CELLS}, o = {};
	const text = (f, own) => f.replace(/(Sheet1!)?(\$?)B(\$?)(\d)(?::(\$?)B(\$?)(\d))?/g, (m, sheet, a, b, r, a2, b2, r2) => !inside(+r) || r2 && !inside(+r2) ? m
		: `Sheet2!${a}B${b}${+r + dr}` + (r2 ? `:${a2}B${b2}${+r2 + dr}` : ''));
	// the numbers: a cell that was cut counts only where all of the area went along
	const sum = (a, b) => { const all = inside(a) && inside(b); let n = 0; for (let r = a; r <= b; r++) if (all || !inside(r)) n += cells['B' + r]; return n; };
	const W = sum(2, 3), P = sum(2, 5), B2 = sum(2, 2), B5 = sum(5, 5);
	const value = {'SUM(B2:B5)': P, 'SUM(B2:B3)': W, 'B2': B2, 'SUM(Sheet1!B2:B5)': P, 'SUM(Sheet1!B2:B3)': W, 'Sheet1!B2': B2, 'SUM(Sheet1!$B$2:$B$3)': W, 'SUM(Whole)': W, 'SUM(Part)': P, 'One*2': B2 * 2, 'SUM(Sheet1!B2:B3)-Sheet1!B5': W - B5};
	for (const [sheet, cell, f] of FORMULAS) o[`Sheet${sheet + 1} ${cell}`] = text(f) + ' = ' + value[f];
	for (const [name, ref] of Object.entries(NAMES)) o[name] = text(ref);
	for (const [sheet, cell, f] of LISTS) o[`list Sheet${sheet + 1} ${cell}`] = text(f);
	o.rule = text('SUM(Sheet1!$B$2:$B$3)>10');
	return o;
};
const cut = (p, box, to, target = 1) => { const [s] = p.S.sheets, from = p.S.at(box), dr = to - 1 - from.r1; return p.act(() => s._moveRange(from, new p.S.A.Range(from.c1, from.r1 + dr, from.c2, from.r2 + dr), false, p.S.sheets[target])); };
for (const [box, first, last] of [['B2:B3', 2, 3], ['B4:B5', 4, 5], ['B3:B4', 3, 4], ['B2:B5', 2, 5], ['B2', 2, 2]]) {
	const [A, B] = [page(), page()], before = seen(B), want = should(before, [first, last], 10 - first);
	A.get(cut(B, box, 10));
	const after = seen(B), other = seen(A);
	for (const what of Object.keys(want)) {
		judge(`cut ${box}, ${what}`, after[what], want[what]);
		judge(`cut ${box}, ${what}, the other person`, other[what], want[what]);
	}
	// the undo of all of it, for both; then once more the same cut
	const u = B.undo();
	A.get(u);
	const back = !u.length ? 'refused' : same(seen(B), before) && same(seen(A), before) ? 'as before' : JSON.stringify(Object.entries(seen(B)).filter(([k, v]) => v !== before[k])) + ' | ' + JSON.stringify(Object.entries(seen(A)).filter(([k, v]) => v !== before[k]));
	// beyond one end of an area: refused, as in cutback.js. One end of an area that a coloured rule looks at, once rules follow (patch 45, AreRulesSure): refused too
	const follows = !!B.S.X.CConditionalFormattingRule.prototype.startListening;
	judge(`cut ${box}, undone`, back, box === 'B3:B4' || follows && box === 'B2' ? 'refused' : 'as before');
}
// the formulas are cut along with their cells (ONLYOFFICE/DocumentServer 3840), and a name of the sheet is written in one of them
{
	const [A, B] = [page(), page()];
	for (const p of [A, B]) { const [s] = p.S.sheets; s.getRange2('A9').setValue('100'); s.getRange2('B9').setValue('3'); s.getRange2('B10').setValue('=B9*2'); s.getRange2('B11').setValue('=Sheet1!B9*2'); s.getRange2('B12').setValue('=SUM(Sheet1!B9:B10)'); s.getRange2('B13').setValue('=SUM(B9:B10)+A9'); }
	A.get(cut(B, 'B9:B13', 20));
	const r = p => ['B21', 'B22', 'B23', 'B24'].map(c => { const x = p.S.sheets[1].getRange2(c); return x.getFormula().replace(/^=/, '') + ' = ' + x.getValue(); }).join(', ');
	const want = 'B20*2 = 6, Sheet2!B20*2 = 6, SUM(Sheet2!B20:B21) = 9, SUM(B20:B21)+Sheet1!A9 = 109';
	judge('formulas cut along', r(B), want);
	judge('formulas cut along, the other person', r(A), want);
	const u = B.undo();
	A.get(u);
	const home = p => ['B10', 'B11', 'B12', 'B13'].map(c => { const x = p.S.sheets[0].getRange2(c); return x.getFormula().replace(/^=/, '') + ' = ' + x.getValue(); }).join(', ');
	for (const p of [A, B]) judge('formulas cut along, undone', home(p), 'B9*2 = 6, Sheet1!B9*2 = 6, SUM(Sheet1!B9:B10) = 9, SUM(B9:B10)+A9 = 109');
}
// only formulas are cut, and what they look at stays: after the undo they look at their own sheet again, not at the one they come back from
{
	const [A, B] = [page(), page()], at = (p, sheet, cells) => cells.map(c => { const x = p.S.sheets[sheet].getRange2(c); return x.getFormula().replace(/^=/, '') + ' = ' + x.getValue(); }).join(', ');
	for (const p of [A, B]) { const [s] = p.S.sheets; s.getRange2('B7').setValue('=B2'); s.getRange2('B8').setValue('=SUM(B2:B5)'); s.getRange2('B9').setValue('=Sheet1!B2'); }
	A.get(cut(B, 'B7:B9', 20));
	for (const p of [A, B]) judge('only formulas cut', at(p, 1, ['B20', 'B21', 'B22']), 'Sheet1!B2 = 5, SUM(Sheet1!B2:B5) = 36, Sheet1!B2 = 5');
	A.get(B.undo());
	for (const p of [A, B]) judge('only formulas cut, undone', at(p, 0, ['B7', 'B8', 'B9']), 'B2 = 5, SUM(B2:B5) = 36, Sheet1!B2 = 5');
}
// cut there and back again, and from the second sheet to the third
{
	const [A, B] = [page(), page()], before = seen(B);
	A.get(cut(B, 'B2:B3', 10));
	const S = B.S, back = B.act(() => S.sheets[1]._moveRange(S.at('B10:B11'), S.at('B2:B3'), false, S.sheets[0]));
	A.get(back);
	const plain = o => JSON.stringify(o).replace(/Sheet1!/g, '');
	judge('cut there and back', plain(seen(B)) === plain(before) ? 'as before' : plain(seen(B)), 'as before');
	judge('cut there and back, the other person', plain(seen(A)) === plain(before) ? 'as before' : plain(seen(A)), 'as before');
	const [C, D] = [page(), page()];
	C.get(cut(D, 'B2:B3', 10));
	C.get(D.act(() => D.S.sheets[1]._moveRange(D.S.at('B10:B11'), D.S.at('G4:G5'), false, D.S.sheets[2])));
	for (const p of [C, D]) judge('cut on to a third sheet', [seen(p)['Sheet2 A2'], seen(p)['Sheet3 A2'], seen(p).Whole, seen(p)['list Sheet3 C1'], seen(p).rule].join(' | ').replace(/Sheet3!G/g, 'G'), 'SUM(G4:G5) = 12 | SUM(G4:G5) = 12 | Sheet3!$G$4:$G$5 | Sheet3!$G$4:$G$5 | SUM(Sheet3!$G$4:$G$5)>10');
}
// a chart: the editor's own call, as the view makes it after the cut
for (const [box, area, want] of [['B2:B3', 'Sheet1!$B$2:$B$3', 'Sheet2!$B$10:$B$11'], ['B2:B3', 'Sheet1!$B$2:$B$5', 'Sheet1!$B$2:$B$5'], ['B2:B5', 'Sheet1!$B$2:$B$5', 'Sheet2!$B$10:$B$13']]) {
	const p = page(), {S} = p, {X} = S;
	let made;
	p.act(() => { made = chart(p, area); });
	const from = S.at(box), range = (s, r1, r2) => new X.Range(s, r1, 1, r2, 1);
	S.wb.handleDrawings = f => f(made);
	S.wb.checkObjectsLock = (ids, f) => f(true);
	S.A.editor.wb.recalculateDrawingObjects = nothing;
	S.A.editor.frameManager = {handleMainDiagram: nothing, isOleEditor: () => false};
	S.step(() => S.wb.handleChartsOnMoveRange(range(S.sheets[0], from.r1, from.r2), range(S.sheets[1], 9, 9 + from.r2 - from.r1)));
	judge(`cut ${box}, chart of ${area}`, made.getAllSeries()[0].val.numRef.f.replace(/'/g, ''), want);
}
console.log(right + ' right, ' + wrong + ' WRONG');
process.exit(wrong ? 1 : 0);
