// Cells are copied with the mouse, and the step is taken back while two people edit: all that came along goes again, what stood there before comes back, and
// what a colleague has done to it since is not lost (P61, OFFICE-24). node copied.js TREE
const T = require('./pages.js')(process.argv[2]), nothing = () => {};
const see = p => p.S.sheets.map((s, n) => {
	const o = [], every = b => b.map(x => x.getName()).join('+'), cells = [];
	s.mergeManager.getAll().forEach(e => o.push('merged ' + e.bbox.getName()));
	s.hyperlinkManager.getAll().forEach(e => o.push('link ' + e.bbox.getName() + ' ' + e.data.Hyperlink.split('/').pop()));
	Object.values(s.aConditionalFormattingRules || {}).forEach(r => o.push('rule ' + every(r.ranges)));
	((s.dataValidations || {}).elems || []).forEach(v => o.push('list ' + every(v.ranges)));
	(s.aProtectedRanges || []).forEach(v => o.push('protected ' + every(v.sqref)));
	s.aComments.forEach(c => o.push('note ' + c.sText + ' ' + s.getCell3(c.nRow, c.nCol).getName()));
	(s.aSparklineGroups || []).forEach(g => g.arrSparklines.forEach(x => o.push('sparkline ' + x.sqRef.getName())));
	(s.TableParts || []).forEach(t => o.push('table ' + t.Ref.getName()));
	for (let r = 0; r < 30; r++) { const h = s.getRowHeight ? s.getRowHeight(r) : 0; if (h === 40) o.push('height ' + (r + 1)); }
	s.getRange3(0, 0, 40, 14)._foreachNoEmpty(c => {
		const f = c.getFormulaParsed(), a = f && f.getArrayFormulaRef(), v = c.getValueWithoutFormat(), x = c.getStyle && c.getStyle(), bold = x && x.font && x.font.getBold && x.font.getBold();
		if (f || v || bold) cells.push(s.getCell3(c.nRow, c.nCol).getName() + '=' + (f ? c.getFormula().replace(/^=/, '') + (a ? '{' + a.getName() + '}' : '') + ':' : '') + v + (bold ? ' bold' : ''));
	});
	return 'Sheet' + (n + 1) + ' ' + o.sort().join('; ') + ' [' + cells.join(' ') + ']';
}).join(' | ');
const link = (p, s, a, name) => { const h = new p.S.X.Hyperlink(), r = s.getRange2(a); h.Hyperlink = 'http://example.com/' + name; h.Ref = r; r.setHyperlink(h); };
const note = (p, s, a, text) => {
	const {X, A} = p.S, v = new A.asc_CCommentData(), at = p.S.at(a);
	Object.assign(v, {nRow: at.r1, nCol: at.c1, bDocument: false, nId: text, sGuid: text, sText: text, coords: new X.asc_CCommentCoords()});
	v.coords.nRow = v.nRow; v.coords.nCol = v.nCol;
	s.aComments.push(v);
};
const page = fill => {
	const p = T.make(), {A, X, wb} = p.S, s = p.S.sheets[0], view = A.editor.wb;
	const model = new Proxy(wb, {get: (t, k) => k === 'addingWorksheet' ? null : t[k]});
	// the window's part for the notes
	p.views = p.S.sheets.map(s => {
		const v = {model: s, workbook: {StartAction: nothing, FinalizeAction: nothing}, draw: nothing, shiftCellWatches: nothing, _getFreezePaneOffset: nothing, getId: () => s.getId(),
			traceDependentsManager: {clearAll: nothing}, collaborativeEditing: {getLockInfo: nothing, lock: (what, then) => then(true)}};
		v.cellCommentator = new X.CCellCommentator(v);
		v.cellCommentator.drawCommentCells = nothing;
		v.cellCommentator.updateAreaComment = nothing;
		return v;
	});
	A.editor.wb = new Proxy(view, {get: (t, k) => k === 'model' ? model : k === 'getWorksheetById' ? id => p.views.find(v => v.getId() === id) : t[k]});
	['w', 'x', 'y', 'z'].forEach((v, i) => s.getRange2(['B2', 'C2', 'B3', 'C3'][i]).setValue(v));
	fill(p, s);
	p.S.start();
	return p;
};
// as the window does it: the cells, then the notes
const move = (a, b, copy, to = 0) => p => {
	const [from, end] = [p.S.at(a), p.S.at(b)];
	p.S.sheets[0]._moveRange(from, end, copy, p.S.sheets[to]);
	p.views[0].cellCommentator.moveRangeComments(from, end, copy, to ? p.views[to] : undefined);
};
const type = (a, v) => p => p.S.sheets[0].getRange2(a).setValue(v), row = (at, add = true) => p => {
	const {A, C} = p.S;
	T.line(p, {row: true, add, at, n: 1});
	p.views[0].cellCommentator.updateCommentsDependencies(add, add ? A.c_oAscInsertOptions.InsertRows : A.c_oAscDeleteOptions.DeleteRows, new A.Range(0, at, C.gc_nMaxCol0, at));
};
let wrong = 0, count = {};
// want: 'back', 'refused', or 'either'. his: the colleague's step after mine; what stands then is right when it is what his step alone makes of the start
const round = (name, fill, mine, his, want = 'back') => {
	const [A, B, only] = [page(fill), page(fill), page(fill)], bad = [];
	try {
		if (his) only.act(() => his(only));
		A.get(B.act(() => mine(B)));
		if (see(A) !== see(B)) bad.push('the pages differ before the undo: ' + see(A) + ' <> ' + see(B));
		if (his) B.get(A.act(() => his(A)));
		const before = see(B), u = B.undo(), got = u.length ? 'back' : 'refused', right = u.length ? see(only) : before;
		A.get(u);
		count[got] = (count[got] || 0) + 1;
		if (see(A) !== see(B)) bad.push('the pages differ: ' + see(A) + '\n        ' + see(B));
		if (want !== 'either' && want !== got) bad.push(got + ', right is ' + want + ' ' + (B.log.slice(-1)[0] || ''));
		if (see(B) !== right) bad.push('stands: ' + see(B) + '\n        right:  ' + right);
		if (bad.length) wrong++;
		console.log(bad.length ? 'WRONG' : 'right', name + ':', bad.length ? bad.join('\n        ') : got);
	} catch (e) { wrong++; console.log('WRONG', name + ':', String(e.stack).slice(0, 400)); }
};
const FILLS = {
	'words': nothing,
	'merged cells': (p, s) => s.getRange2('B2:C3').merge(0),
	'a link': (p, s) => link(p, s, 'B2', 'mine'),
	'a merge and a link over it': (p, s) => { s.getRange2('B2:C2').merge(0); link(p, s, 'B2:C2', 'mine'); },
	'a note': (p, s) => note(p, s, 'B2', 'n1'),
	'a coloured rule': (p, s) => p.S.rule(s, 'B2:B3', 'B2="w"'),
	'a list': (p, s) => T.val(p.S, s, ['B2:B3'], '"a,b"'),
	'a formula': (p, s) => s.getRange2('B2').setValue('=C3'),
	'bold cells': (p, s) => s.getRange2('B2:C2').setBold(true),
	'an array formula': (p, s) => { const r = s.getRange2('B2:B3'); r.setValue('=C2:C3', null, null, r.bbox); },
	'a table': (p, s) => { s.autoFilters.handlers = s.handlers = p.S.wb.handlers = {trigger: (name, t) => name === 'changeRefTablePart' && p.S.wb.dependencyFormulas.changeTableRef(t)}; s.autoFilters.addAutoFilter('TableStyleLight9', new p.S.A.Range(1, 1, 2, 2)); },
	'a protected area': (p, s) => { const v = new p.S.A.CProtectedRange(s); v.sqref = [p.S.at('B2:C2')]; v.name = 'mine'; s.aProtectedRanges = [v]; },
	'a high row': (p, s) => s.setRowHeight(40, 1, 1, true),
};
const UNDER = {
	'': nothing,
	'words': (p, s) => { s.getRange2('E10').setValue('under'); s.getRange2('F11').setValue('under2'); },
	'a merge': (p, s) => { s.getRange2('E10').setValue('under'); s.getRange2('E10:F10').merge(0); },
	'a link': (p, s) => link(p, s, 'E11', 'under'),
	'a note': (p, s) => note(p, s, 'E10', 'n2'),
	'a rule and a list': (p, s) => { p.S.rule(s, 'E10:E12', 'E10="w"'); T.val(p.S, s, ['F9:F11'], '"c,d"'); },
};
const copy = move('B2:C3', 'E10:F11', true);
for (const [what, fill] of Object.entries(FILLS)) {
	const want = what === 'a protected area' ? 'refused' : 'back';		// what guards cells is not taken back by us at all
	for (const [under, below] of Object.entries(UNDER)) round('copied ' + what + (under ? ' over ' + under : ''), (p, s) => { fill(p, s); below(p, s); }, copy, null, want);
	round('copied ' + what + ' to the other sheet', fill, move('B2:C3', 'E10:F11', true, 1), null, what === 'a list' ? 'refused' : want);
	round('copied ' + what + ', a colleague puts in a row above', fill, copy, row(0), 'either');
	round('copied ' + what + ', a colleague deletes a row between', fill, copy, row(5, false), 'either');
	round('copied ' + what + ', a colleague writes beside it', fill, copy, type('H10', 'his'), want);
	round('copied ' + what + ' over a part of itself', fill, move('B2:C3', 'C3:D4', true), null, 'either');
}
const [M, W, K] = [FILLS['merged cells'], FILLS.words, FILLS['a link']];
round('a colleague writes into the copy', M, copy, type('E10', 'his'), 'refused');
round('a colleague unmerges the copy', M, copy, p => p.S.sheets[0].getRange2('E10:F11').unmerge(), 'refused');
round('a colleague merges cells of the copy', W, copy, p => p.S.sheets[0].getRange2('E10:F10').merge(0), 'refused');
round('a colleague puts a link there', W, copy, p => link(p, p.S.sheets[0], 'E10', 'his'), 'refused');
round('a colleague removes the link of the copy', K, copy, p => p.S.sheets[0].getRange2('E10:F11').cleanHyperlinks(), 'refused');
round('a colleague puts in a row inside the copy', M, copy, row(10), 'either');
round('a colleague merges beside it', M, copy, p => p.S.sheets[0].getRange2('H10:I10').merge(0));
round('a colleague unmerges what I copied from', M, copy, p => p.S.sheets[0].getRange2('B2:C3').unmerge());
console.log(JSON.stringify(count), wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
