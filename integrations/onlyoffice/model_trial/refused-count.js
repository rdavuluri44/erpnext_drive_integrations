// How often an undo is refused on a sheet with a filtered table, a total row, a list, a coloured rule and a chart: each ordinary step of mine against each step of a colleague,
// and with the cells held by him when I press undo (P61, OFFICE-24). It counts; WRONG is a result that is not as it should be. node refused-count.js SDKJS
const T = require('./pages.js')(process.argv[2]), nothing = () => {};
const chartTools = p => {
	const {S} = p, F = S.w.AscFormat, s = S.sheets[0], Asc = S.w.Asc, all = F.DrawingObjectsController.prototype, res = Object.create(all);
	res.drawingObjects = Object.assign(Object.create(F.DrawingObjects.prototype), {getWorksheetModel: () => s, getWorksheet: () => ({model: s}), convertMetric: v => v / 4,
		getScrollOffset: () => ({getX: () => 0, getY: () => 0}), getContextWidth: () => 900, getContextHeight: () => 600, sendGraphicObjectProps: nothing, showDrawingObjects: nothing});
	Object.assign(res, {selectedObjects: [], selection: {}, objectsForRecalculate: {}, startRecalculate: nothing, resetSelection: nothing, selectObject: nothing, recalculate: nothing});
	res.getChartSpace = function (...o) { return this.made = all.getChartSpace.apply(this, o); };
	res.getSelectedObjectsByTypes = function () { return {charts: this.made ? [this.made] : []}; };
	Object.assign(Asc.editor.wb = Asc.editor.wb || {}, {StartAction: nothing, FinalizeAction: nothing, wsViews: []});
	return res;
};
const addChart = p => {
	const {S} = p, Asc = S.w.Asc, o = new Asc.asc_ChartSettings(), c = chartTools(p);
	o.putType(0); o.putStyle(2); o.putRange("'" + S.sheets[0].getName() + "'!$B$3:$B$12"); o.putInColumns(true);
	c.addChartDrawingObject(o);
};
const charts = p => p.S.sheets[0].Drawings.map(x => x.graphicObject);
// B3:D13: headings, ten records (rows 4 to 13), a total in row 14; column A says in which row a cell stood; rows 6 and 9 hidden by the filter
const page = (more, n) => {
	const p = T.make(), {A, X, wb, C} = p.S, s = p.S.sheets[0], put = (a, v) => s.getRange2(a).setValue(v);
	p.S.A.editor.isSkipAddIdToBaseObject = false;
	C.g_oIdCounter.Set_UserId('1');
	for (let r = 1; r <= 24; r++) put('A' + r, 'r' + r);
	['Num', 'Kind', 'Sum'].forEach((h, i) => put('BCD'[i] + 3, h));
	for (let r = 4; r <= 13; r++) { put('B' + r, String(40 - r)); put('C' + r, 'k' + r); put('D' + r, '=B' + r + '*2'); }
	s.autoFilters.addAutoFilter('TableStyleLight9', new A.Range(1, 2, 3, 12));
	const t = s.TableParts[0];
	if (more.total) {
		put('B14', '=SUBTOTAL(109,Table1[Num])');
		t.TotalsRowCount = 1;
		t.Ref = new A.Range(1, 2, 3, 13);
		wb.dependencyFormulas.changeTableRef(t);
	}
	if (more.filter) {
		const c = t.AutoFilter.addFilterColumn();
		c.ColId = 1; c.Filters = new X.Filters();
		for (let r = 4; r <= 13; r++) if (r !== 6 && r !== 9) c.Filters.Values['k' + r] = true;
		[6, 9].forEach(r => s.setRowHidden(true, r - 1, r - 1));
	}
	put('F1', '=SUM(Table1[Num])');
	p.S.sheets[1].getRange2('A1').setValue('=COUNTA(Sheet1!$C$4:$C$13)');
	if (more.rule) p.S.rule(s, 'B4:B13', 'B4>30');
	if (more.list) T.val(p.S, s, ['C4:C13'], '"k4,k5"');
	p.S.start();
	return p;
};
const see = p => p.S.sheets.map(s => {
	const o = [], every = b => b.map(x => x.getName()).join('+'), cells = [];
	(s.TableParts || []).forEach(t => o.push(t.DisplayName + ' ' + t.Ref.getName() + (t.AutoFilter ? ' filter ' + t.AutoFilter.Ref.getName() + ' ' + (t.AutoFilter.FilterColumns || []).length : '') +
		(t.isTotalsRow() ? ' total' : '') + ' ' + t.TableColumns.map(c => c.getTableColumnName()).join()));
	Object.values(s.aConditionalFormattingRules || {}).forEach(r => o.push('rule ' + every(r.ranges) + ' ' + r.aRuleElements[0].Text));
	((s.dataValidations || {}).elems || []).forEach(v => o.push('list ' + every(v.ranges)));
	s.mergeManager.getAll().forEach(e => o.push('merged ' + e.bbox.getName()));
	(s.Drawings || []).map(x => x.graphicObject).filter(g => !g.bDeleted).forEach(g => o.push('chart ' + g.spPr.xfrm.offX + ' ' + (g.getAllSeries ? g.getAllSeries().map(x => x.val && x.val.numRef && x.val.numRef.f).join() : '')));
	for (let r = 0; r < 30; r++) if (s.getRowHidden(r)) o.push('hidden ' + (r + 1));
	s.getRange3(0, 0, 34, 10)._foreachNoEmpty(c => {
		const v = c.getValueWithoutFormat(), f = c.isFormula() ? c.getFormula() : '';
		if (v || f) cells.push(s.getCell3(c.nRow, c.nCol).getName() + '=' + (f ? f + ':' : '') + v);
	});
	return o.sort().join('; ') + ' [' + cells.sort().join(' ') + ']';
}).join(' | ');
const type = (a, v) => p => p.S.sheets[0].getRange2(a).setValue(v), line = (row, at, add, n = 1) => p => T.line(p, {row, add, at, n}), table = f => p => f(p.S.sheets[0].autoFilters, p);
const STYLE = p => p.S.A.c_oAscChangeTableStyleInfo;
const part = (where, add) => p => {			// cells of the table only
	const s = p.S.sheets[0], cells = s.getRange2(where);
	s.shiftDataValidation(add, add ? p.S.A.c_oAscInsertOptions.InsertCellsAndShiftDown : p.S.A.c_oAscDeleteOptions.DeleteCellsAndShiftTop, cells.bbox, true);
	if (add) cells.addCellsShiftBottom(); else cells.deleteCellsShiftUp();
};
const MINE = {
	'a word typed in the table': type('C7', 'mine'), 'a number typed in the table': type('B7', '99'), 'a formula typed in the table': type('D7', '=B7*3'), 'a word typed beside it': type('H7', 'mine'),
	'a row put into the table': line(true, 7, true), 'table cells put in': part('B8:D8', true), 'a row of the table deleted': line(true, 7, false), 'three rows of the table deleted': line(true, 6, false, 3),
	'table cells deleted': part('B8:D8', false), 'the last record deleted': line(true, 12, false), 'a row above the table put in': line(true, 1, true), 'a row below the table deleted': line(true, 18, false),
	'a column put into the table': line(false, 2, true), 'a column of the table deleted': line(false, 2, false), 'a column beside it deleted': line(false, 7, false),
	'rows sorted': p => p.S.sheets[0].getRange2('B4:D13').sort(p.S.A.c_oAscSortOptions.Ascending, 1),
	'table cells cut and put beside it': p => { const s = p.S.sheets[0]; s._moveRange(p.S.at('B7:D8'), p.S.at('H7:J8'), false, s); },
	'table cells copied beside it': p => { const s = p.S.sheets[0]; s._moveRange(p.S.at('B7:D8'), p.S.at('H7:J8'), true, s); },
	'the total row switched': table((f, p) => f.changeFormatTableInfo('Table1', STYLE(p).rowTotal, !p.S.sheets[0].TableParts[0].isTotalsRow())),
	'the table renamed': table(f => f.changeDisplayNameTable('Table1', 'Mine')), 'the table made longer or shorter': table((f, p) => f.changeTableRange('Table1', new p.S.A.Range(1, 2, 3, 10))),
	'a chart put in': addChart, 'the chart moved': [addChart, p => charts(p)[0].spPr.xfrm.setOffX(200)], 'the chart deleted': [addChart, p => charts(p)[0].setBDeleted(true)],
};
const HIS = {
	'nothing': null, 'types in another row of the table': type('C11', 'his'), 'types beside the table': type('G20', 'his'), 'types on another sheet': p => p.S.sheets[1].getRange2('C3').setValue('his'),
	'puts a row in above the table': line(true, 0, true), 'puts a row in below the table': line(true, 20, true), 'puts a row into the table': line(true, 10, true), 'deletes another row of the table': line(true, 10, false),
	'puts a column in beside the table': line(false, 8, true), 'sorts the table': MINE['rows sorted'], 'puts a chart in': addChart,
};
const SHEETS = {'table': {}, 'table with a filter': {filter: 1}, 'table with a total row': {total: 1}, 'filter, total row, list': {filter: 1, total: 1, list: 1}, 'filter, total row, list, coloured rule': {filter: 1, total: 1, list: 1, rule: 1}};
const sum = {}, by = {}, wrong = [], off = {}, lock = {kept: 0, lost: 0, 'sent something': 0}, why = {};
const add = (o, k, i) => { (o[k] = o[k] || [0, 0])[i]++; };
for (const [sheet, more] of Object.entries(SHEETS)) for (const [mine, does] of Object.entries(MINE)) for (const [his, act] of Object.entries(HIS)) for (const held of his === 'nothing' ? [false, true] : [false]) {
	const name = [sheet, mine, his].join(' / '), bad = [];
	let where = 'start';
	try {
		const [A, B, late] = [1, 2, 3].map(() => page(more)), sent = [], pass = (s, to) => { sent.push(...s); to.get(s); };
		const steps = [].concat(does);
		where = 'my step';
		steps.slice(0, -1).forEach(f => pass(B.act(() => f(B)), A));
		const before = see(B), s1 = B.act(() => steps[steps.length - 1](B));
		if (!s1.length || see(B) === before) { add(off, mine + ': changes nothing here', 0); continue; }
		pass(s1, A);
		const mid = see(B);
		where = 'his step';
		if (act) { pass(A.act(() => act(A)), B); if (see(B) === mid) { add(off, his + ': changes nothing here', 0); continue; } }
		if (see(A) !== see(B)) { add(off, 'the pages differ before any undo: ' + mine + ' / ' + his, 0); continue; }
		where = 'undo';
		const was = see(B);
		if (held) {
			let kept;
			try { kept = B.denied(); } catch (e) { lock['sent something']++; bad.push(String(e.message)); }
			lock[kept ? 'kept' : 'lost']++;
			if (see(B) !== was) bad.push('refused for the lock, and something changed');
		}
		const u = B.undo(), back = u.length > 0;
		pass(u, A);
		if (see(A) !== see(B)) bad.push('the pages differ after the undo');
		late.get(sent);
		if (see(late) !== see(B)) bad.push('opened late: ' + see(late));
		if (!back && see(B) !== was) bad.push('refused, and something changed');
		if (back && !act && see(B) !== before) bad.push('not as before: ' + see(B) + '\n      before: ' + before);
		if (bad.length) wrong.push(name + (held ? ' (held first)' : '') + ': ' + (back ? 'back' : 'refused') + '; ' + bad.join('\n      '));
		if (held) { lock[back ? 'then back' : 'then refused'] = (lock[back ? 'then back' : 'then refused'] || 0) + 1; continue; }
		add(sum, his, back ? 0 : 1);
		add(by, mine + (act ? ' + colleague' : ''), back ? 0 : 1);
		add(sum, 'SHEET ' + sheet, back ? 0 : 1);
		if (!back) { const r = (B.log.slice(-1)[0] || '?').replace('undoOwnStep refused: ', '').replace(/,? \d+ of \d+ followed/, '').slice(0, 70); why[r] = (why[r] || 0) + 1; if (!act) console.log('refused with nobody in between:', name, '|', r); }
	} catch (e) { add(off, 'threw at ' + where + ': ' + mine + ' / ' + (where === 'his step' ? his : '') + ' ' + String(e.stack).split('\n').slice(0, 2).join(' ').slice(0, 220), 0); }
}
const show = (t, o) => { console.log('\n' + t); Object.entries(o).forEach(([k, [a, b]]) => console.log(`  ${k}: ${b} of ${a + b} refused`)); };
show('BY WHAT THE COLLEAGUE DID SINCE, AND BY SHEET', sum);
show('BY MY STEP', by);
console.log('\nREASONS', JSON.stringify(why), '\nCELLS HELD BY HIM WHEN I PRESS UNDO', JSON.stringify(lock));
console.log('\nLEFT OUT'); Object.entries(off).forEach(([k, v]) => console.log('  ' + v[0] + 'x ' + k));
console.log('\nWRONG ' + wrong.length); wrong.slice(0, 25).forEach(x => console.log('  ' + x.slice(0, 1500)));
process.exit(wrong.length ? 1 : 0);
