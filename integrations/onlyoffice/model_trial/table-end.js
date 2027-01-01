// The last records of a table are deleted and the step is taken back while two people edit: the rows are in the table again, with its filter, total row, rules, lists, names and
// formulas, on both pages and for one who opens the file late. Refused once the table has another size than my step has left it with (P61, OFFICE-24). node table-end.js TREE
const T = require('./pages.js')(process.argv[2]), nothing = () => {};
// with patch 45 a step that reaches a rule with a formula is refused once somebody has moved cells on its sheet, so those cases run without the rule too
const HAS45 = require('fs').readFileSync(process.argv[2] + '/cell/model/UndoTrace.js', 'utf8').includes('prototype.AreRulesSure'), SURE = 'a rule with a formula';
const bare = p => p.bare = true;
const MORE = {
	'': nothing,
	'total row': p => p.total = true,
	'one record': p => p.last = 4,
	'filtered': p => p.hide = [5, 7],
	'filtered, the last record hidden': p => p.hide = [5, 8],
	'another table below': p => p.below = 10,
	'another table right below': p => p.below = 9,
	'filled cells right below': p => p.S.sheets[0].getRange2('B9').setValue('under'),
	'merged cells right below': p => { p.S.sheets[0].getRange2('B9').setValue('under'); p.S.sheets[0].getRange2('B9:C9').merge(0); },
	'no table, a filter only': p => p.plain = true,
};
// B3:C8: a heading and the records 4 to 8; column A says in which row a cell stood
const page = more => {
	const p = T.make(), {A, X, wb} = p.S, s = p.S.sheets[0], put = (a, v) => s.getRange2(a).setValue(v);
	p.last = 8;
	more(p);
	// as the editor does it: a table that gets another area tells the formulas
	s.autoFilters.handlers = s.handlers = wb.handlers = {trigger: (name, t) => name === 'changeRefTablePart' && wb.dependencyFormulas.changeTableRef(t)};
	for (let r = 1; r <= 16; r++) put('A' + r, 'r' + r);
	put('B3', 'Num');
	put('C3', 'Kind');
	for (let r = 4; r <= p.last; r++) { put('B' + r, String(r)); put('C' + r, 'k' + r); }
	s.autoFilters.addAutoFilter(p.plain ? null : 'TableStyleLight9', new A.Range(1, 2, 2, p.last - 1));
	const t = s.TableParts[0];
	if (p.total) {
		put('B' + (p.last + 1), '=SUBTOTAL(109,Table1[Num])');
		t.TotalsRowCount = 1;
		t.Ref = new A.Range(1, 2, 2, p.last);
		wb.dependencyFormulas.changeTableRef(t);
	}
	if (p.below) {
		put('B' + p.below, 'Other');
		put('C' + p.below, 'Two');
		put('B' + (p.below + 1), 'o1');
		put('B' + (p.below + 2), 'o2');
		s.autoFilters.addAutoFilter('TableStyleLight9', new A.Range(1, p.below - 1, 2, p.below + 1));
	}
	if (p.hide) {
		const c = t.AutoFilter.addFilterColumn();
		c.ColId = 1;
		c.Filters = new X.Filters();
		for (let r = 4; r <= 8; r++) if (!p.hide.includes(r)) c.Filters.Values['k' + r] = true;
		p.hide.forEach(r => s.setRowHidden(true, r - 1, r - 1));
	}
	put('E1', '=SUM(B4:B' + p.last + ')');
	put('E2', p.plain ? '=COUNTA(C4:C8)' : '=SUM(Table1[Num])');
	p.S.sheets[1].getRange2('A1').setValue('=COUNTA(Sheet1!$C$4:$C$' + p.last + ')');
	wb.dependencyFormulas.addDefName('N', 'Sheet1!$B$4:$B$' + p.last, null, false);
	if (!p.bare) p.S.rule(s, 'B4:B' + p.last, 'B4>5');
	T.val(p.S, s, ['C4:C' + p.last], '"k4,k5"');
	p.S.start();
	return p;
};
const see = p => p.S.sheets.map(s => {
	const o = [], every = b => b.map(x => x.getName()).join('+'), cells = [];
	(s.TableParts || []).forEach(t => o.push(t.DisplayName + ' ' + t.Ref.getName() + (t.AutoFilter ? ' filter ' + t.AutoFilter.Ref.getName() + ' ' + (t.AutoFilter.FilterColumns || []).length : '') +
		(t.isTotalsRow() ? ' total' : '') + ' ' + t.TableColumns.map(c => c.getTableColumnName()).join()));
	if (s.AutoFilter) o.push('filter ' + s.AutoFilter.Ref.getName());
	Object.values(s.aConditionalFormattingRules || {}).forEach(r => o.push('rule ' + every(r.ranges)));
	((s.dataValidations || {}).elems || []).forEach(v => o.push('list ' + every(v.ranges)));
	s.mergeManager.getAll().forEach(e => o.push('merged ' + e.bbox.getName()));
	for (let r = 0; r < 24; r++) if (s.getRowHidden(r)) o.push('hidden ' + (r + 1));
	s.getRange3(0, 0, 30, 8)._foreachNoEmpty(c => {
		const v = c.getValueWithoutFormat(), f = c.isFormula() ? c.getFormula() : '';
		if (v || f) cells.push(s.getCell3(c.nRow, c.nCol).getName() + '=' + (f ? f + ':' : '') + v);
	});
	return o.sort().join('; ') + ' [' + cells.sort().join(' ') + ']';
}).join(' | ') + ' | N ' + p.S.wb.dependencyFormulas.getDefNameByName('N', null).ref;
// rows as they are called at the start, [first, number], from the bottom up
const out = (...blocks) => (p, isCells) => blocks.forEach(([r, n]) => {
	const s = p.S.sheets[0];
	if (!isCells) return T.line(p, {row: true, add: false, at: r - 1, n});
	const cells = s.getRange2('B' + r + ':C' + (r + n - 1));
	s.shiftDataValidation(false, p.S.A.c_oAscDeleteOptions.DeleteCellsAndShiftTop, cells.bbox, true);
	cells.deleteCellsShiftUp();
});
const row = (r, add = true) => p => T.line(p, {row: true, add, at: r - 1, n: 1}), type = (a, v) => p => p.S.sheets[0].getRange2(a).setValue(v);
const table = f => p => f(p.S.sheets[0].autoFilters, p);
let wrong = 0;
const count = {};
const say = (name, got, bad) => {
	count[got] = (count[got] || 0) + 1;
	if (bad.length) wrong++;
	console.log(bad.length ? 'WRONG' : 'right', name + ':', bad.length ? bad.join('\n        ') : got);
};
// his: [his step, the same on a sheet where I have done nothing] or nothing
const round = (name, more, mine, his, want = 'back', isCells = false, isHisBack = false, why = '') => {
	const [A, B, late, only] = [1, 2, 3, 4].map(() => page(more)), bad = [], sent = [], pass = (s, to) => { sent.push(...s); to.get(s); };
	name = (isCells ? 'cells: ' : '') + name;
	try {
		if (his && !isHisBack) only.act(() => his[1](only));
		pass(B.act(() => mine(B, isCells)), A);
		const mid = see(B);
		if (his) pass(A.act(() => his[0](A)), B);
		if (isHisBack) {
			pass(A.undo(), B);
			if (see(B) !== mid) bad.push('his own undo: ' + see(B) + '\n        ' + mid);
		}
		const before = see(B), u = B.undo(), got = u.length ? 'back' : 'refused', right = u.length ? see(only) : before;
		pass(u, A);
		late.get(sent);
		if (see(A) !== see(B)) bad.push('the pages differ: ' + see(A) + '\n        ' + see(B));
		if (see(late) !== see(B)) bad.push('opened late: ' + see(late) + '\n        ' + see(B));
		if (want !== 'either' && want !== got) bad.push(got + ', right is ' + want + ' ' + (B.log.slice(-1)[0] || ''));
		if (why && !(B.log.slice(-1)[0] || '').includes(why)) bad.push('refused for another reason: ' + (B.log.slice(-1)[0] || ''));
		if (see(B) !== right) bad.push('stands: ' + see(B) + '\n        right:  ' + right);
		say(name, got, bad);
	} catch (e) { say(name, 'threw', [String(e.stack).slice(0, 500)]); }
};
const MINE = {
	'the last record': out([8, 1]),
	'the last two': out([7, 2]),
	'the last and one in the middle': out([8, 1], [5, 1]),
	'the last, the one before it, and one in the middle': out([8, 1], [7, 1], [5, 1]),
	'one in the middle': out([6, 1]),
	'the last, and rows under the table': out([8, 3]),
};
for (const isCells of [false, true]) {
	for (const [name, mine] of Object.entries(MINE)) for (const [what, more] of Object.entries(MORE)) {
		if (what === 'one record' || (/under/.test(name) && (isCells || what)) || (isCells && /below/.test(what))) continue;
		// without a name the list cannot be told to grow
		round(name + (what ? ', ' + what : ''), more, mine, null, more === MORE['no table, a filter only'] && name !== 'one in the middle' ? 'refused' : 'back', isCells);
	}
	round('the only record', MORE['one record'], out([4, 1]), null, 'either', isCells);
	round('the last record, filled cells right below', MORE['filled cells right below'], MINE['the last record'], null, 'back', isCells);
	round('the last record, another table below', MORE['another table below'], MINE['the last record'], null, 'either', isCells);
	round('the last record, another table right below', MORE['another table right below'], MINE['the last record'], null, 'either', isCells);
	round('the total row', MORE['total row'], out([9, 1]), null, 'refused', isCells);
	round('the last record and the total row', MORE['total row'], out([8, 2]), null, 'refused', isCells);
	for (const [name, mine, n] of [['the last record', MINE['the last record'], 1], ['the last two', MINE['the last two'], 2], ['the last and one in the middle', MINE['the last and one in the middle'], 2]])
		for (const [what, now, alone, want] of [
			['he types in the table', type('C4', 'his'), type('C4', 'his'), 'back'],
			['he puts in a row above the table', row(2), row(2), 'back'],
			['he takes a row above the table out', row(1, false), row(1, false), 'back'],
			['he puts in a row of the table', row(5), nothing, 'refused'],
			['he deletes a row of the table', row(4, false), nothing, 'refused'],
			['he puts in a row far below', row(13), row(13 + n), 'back'],
			['he makes the table longer', table((f, p) => f.changeTableRange('Table1', new p.S.A.Range(1, 2, 2, 8 - n))), nothing, 'refused'],
			['he makes the table shorter', table((f, p) => f.changeTableRange('Table1', new p.S.A.Range(1, 2, 2, 4))), nothing, 'refused'],
			['he gives the table another name', table(f => f.changeDisplayNameTable('Table1', 'Mine')), nothing, 'refused'],
			['he turns the total row on', table((f, p) => f.changeFormatTableInfo('Table1', p.S.A.c_oAscChangeTableStyleInfo.rowTotal, true)), nothing, 'refused'],
		]) {
			if (isCells && /far below/.test(what)) continue;		// it would part his row
			const isMoved = HAS45 && /above the table|far below/.test(what);
			round(name + ', ' + what, nothing, mine, [now, alone], isMoved ? 'refused' : want, isCells, false, isMoved ? SURE : '');
			if (isMoved) round(name + ', ' + what + ', no coloured rule', bare, mine, [now, alone], want, isCells);
			// the sum stands in the row that he takes out: nothing tells that it is the same one
			if (!/longer|shorter|name|total/.test(what)) round(name + ', ' + what + ', and takes it back', nothing, mine, [now], /above the table out/.test(what) ? 'refused' : 'either', isCells, true);
		}
	round('he types right under the table', nothing, MINE['the last record'], [type('B8', 'his'), type('B9', 'his')], 'back', isCells);
	round('he types right under the table, and takes it back', nothing, MINE['the last record'], [type('B8', 'his')], 'back', isCells, true);
}
// each deletes the last record, one after the other, and both take it back. The second one's comes back, the first one is refused in either order:
// the other's row went, or came back, right beside his own, and nothing tells which of the two stood above the other
for (const isCells of [false, true]) for (const isFirst of [true, false]) for (const kind of ['', 'total row', 'filtered']) {
	const name = (isCells ? 'cells: ' : '') + 'both delete the last record, the ' + (isFirst ? 'first' : 'second') + ' one takes it back first' + (kind ? ', ' + kind : '');
	const [A, B, late] = [1, 2, 3].map(() => page(MORE[kind])), sent = [], bad = [], backs = [], pass = (s, to) => { sent.push(...s); to.get(s); };
	try {
		pass(A.act(() => out([8, 1])(A, isCells)), B);
		pass(B.act(() => out([7, 1])(B, isCells)), A);
		for (const [me, you] of isFirst ? [[A, B], [B, A]] : [[B, A], [A, B]]) {
			const was = see(me), u = me.undo();
			backs.push(u.length);
			pass(u, you);
			if (!u.length && see(me) !== was) bad.push('refused, and something changed');
			if (see(A) !== see(B)) bad.push('the pages differ: ' + see(A) + '\n        ' + see(B));
		}
		late.get(sent);
		if (see(late) !== see(A)) bad.push('opened late: ' + see(late));
		const only = page(MORE[kind]), names = backs.map(x => x ? 'back' : 'refused').join();
		only.act(() => out([8, 1])(only, isCells));
		if (names !== (isFirst ? 'refused,back' : 'back,refused')) bad.push(names + ' ' + A.log.slice(-1)[0]);
		if (see(A) !== see(only)) bad.push('stands: ' + see(A) + '\n        right:  ' + see(only));
		say(name + ', ' + names, 'both', bad);
	} catch (e) { say(name, 'threw', [String(e.stack).slice(0, 500)]); }
}
console.log(JSON.stringify(count), wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
