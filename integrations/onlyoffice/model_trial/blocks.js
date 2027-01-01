// One step that deletes several blocks of rows, as deleting the visible rows of a filtered list does, and its undo: coloured rules, merged cells, links,
// lists and values are as before, on both pages and for one who opens the file late. A refusal must leave everything as it was.
// What is right is counted here by the names of the rows, with no code of the editor.
// node blocks.js TREE [ROUNDS] [SEED] [SHOW]
const [, , tree, rounds = 40, seed = 1, show = 3] = process.argv;
const T = require('./pages.js')(tree), withLists = require('fs').readFileSync(tree + '/cell/model/DataValidation.js', 'utf8').includes('getFollowed');
const withRules = require('fs').readFileSync(tree + '/cell/model/ConditionalFormatting.js', 'utf8').includes('shiftRelativeFormula');      // the formulas of rules go along with rows (OFFICE-28)
let q = +seed * 7919 + 1;
const rnd = n => (q = (q * 48271) % 2147483647) % n, pick = a => a[rnd(a.length)], N = 60, L = i => String.fromCharCode(65 + i);
// a made-up sheet: {rows: [names], items: [{kind, c1, c2, text, blocks: [[first, last], ...]}], hidden}
const put = (p, all) => {
	const {X, A, C, sheets: [s]} = p.S;
	for (let r = 0; r < N; r++) s.getRange3(r, 0, r, 0).setValue('n' + r);
	if (all.isFull) for (let r = 0; r < 45; r++) for (let c = 1; c < 24; c++) s.getRange3(r, c, r, c).setValue('x' + r + '-' + c);
	all.items.forEach((o, n) => {
		const boxes = o.blocks.map(([a, b]) => new A.Range(o.c1, a, o.c2, b));
		if (o.kind === 'rule') {
			const v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF();
			v.ranges = boxes; f.Text = o.text; v.type = A.ECfType.expression; v.aRuleElements.push(f); v.id = 'r' + n;
			s.addCFRule(v);
		} else if (o.kind === 'merged') s.mergeManager.add(boxes[0], 1);
		else if (o.kind === 'link') { const h = new X.Hyperlink(); h.Hyperlink = 'http://example.com/' + n; h.Ref = s.getRange3(boxes[0].r1, boxes[0].c1, boxes[0].r2, boxes[0].c2); s.hyperlinkManager.add(boxes[0], h); }
		else T.val(p.S, s, boxes.map(b => b.getName()), o.text).Id = 'v' + n;
	});
	all.hidden.forEach(r => s.setRowHidden(true, r, r));
	p.S.start();
};
const boxesOf = list => {                                   // cells, so that a rule in pieces is the same rule
	const cells = [];
	list.forEach(b => { for (let r = b.r1; r <= b.r2; r++) for (let c = b.c1; c <= b.c2; c++) cells.push(L(c) + (r + 1)); });
	return cells.sort().join();
};
const seen = (text, isAlone) => isAlone || withRules ? text : text.replace(/^(r\d+ \S+) .*$/gm, '$1');
const page = p => {
	const {sheets: [s], A} = p.S, o = [], values = [], everything = new A.Range(0, 0, 25, 200);
	for (let r = 0; r < N + 20; r++) values.push(s.getRange3(r, 0, r, 0).getValue() + (s.getRowHidden(r) ? '-' : ''));
	Object.values(s.aConditionalFormattingRules || {}).forEach(v => o.push(v.id + ' ' + boxesOf(v.ranges) + ' ' + v.aRuleElements[0].Text));
	s.mergeManager.get(everything).all.forEach(e => o.push('merged ' + e.bbox.getName()));
	s.hyperlinkManager.get(everything).all.forEach(e => o.push('link ' + e.bbox.getName() + ' ' + e.data.Hyperlink));
	((s.dataValidations || {}).elems || []).forEach(v => o.push(v.Id + ' ' + boxesOf(v.ranges) + ' ' + v.formula1.text));
	return values.join() + '\n' + o.sort().join('\n');
};
const grid = p => { const t = []; p.S.sheets.forEach(s => s.getRange3(0, 0, 90, 40)._foreachNoEmpty(c => { const v = c.getValue(); if (v) t.push(c.nRow + ',' + c.nCol + v); })); return t.join(); };
// the same page when only the colleague has done something, counted here
const counted = (all, theirs) => {
	const at = r => r + (theirs && theirs.add ? (r >= theirs.at ? theirs.n : 0) : 0), del = theirs && !theirs.add ? theirs : null;
	const row = r => del ? (r < del.at ? r : r < del.at + del.n ? null : r - del.n) : at(r);
	const ref = t => t.replace(/(\$?[A-Z]\$)(\d+)/g, (m, c, r) => c + (row(r - 1) + 1));
	const values = [], o = [];
	for (let r = 0; r < N; r++) if (row(r) !== null) values[row(r)] = 'n' + r + (all.hidden.includes(r) ? '-' : '');
	for (let r = 0; r < N + 20; r++) values[r] = values[r] || '';
	all.items.forEach((x, n) => {
		const boxes = x.blocks.map(([a, b]) => {
			const rows = [];
			for (let r = a; r <= b; r++) if (row(r) !== null) rows.push(row(r));
			return rows.length ? {r1: rows[0], r2: rows[rows.length - 1], c1: x.c1, c2: x.c2} : null;
		}).filter(Boolean);
		if (!boxes.length) return;
		const one = boxes[0], name = L(one.c1) + (one.r1 + 1) + (one.r1 === one.r2 && one.c1 === one.c2 ? '' : ':' + L(one.c2) + (one.r2 + 1));
		o.push(x.kind === 'rule' ? 'r' + n + ' ' + boxesOf(boxes) + ' ' + ref(x.text) : x.kind === 'merged' ? 'merged ' + name : x.kind === 'link' ? 'link ' + name + ' http://example.com/' + n : 'v' + n + ' ' + boxesOf(boxes) + ' ' + ref(x.text));
	});
	return values.join() + '\n' + o.sort().join('\n');
};
// any other step, taken back by one person while nobody else does anything: all has to be as before
const other = (p, o) => {
	const {A, sheets} = p.S, s = sheets[0], I = A.c_oAscInsertOptions, D = A.c_oAscDeleteOptions, B = new A.Range(o.c1, o.r1, o.c2, o.r2), R = s.getRange3(o.r1, o.c1, o.r2, o.c2), say = (add, t) => withLists && s.shiftDataValidation(add, (add ? I : D)[t], B, true);
	if (o.kind === 'cut') s._moveRange(B, new A.Range(o.c1 + o.dc, o.r1 + o.dr, o.c2 + o.dc, o.r2 + o.dr), false, sheets[o.to]);
	if (o.kind === 'columns') T.line(p, {row: false, add: o.add, at: o.c1, n: o.c2 - o.c1 + 1});
	if (o.kind === 'down') { R.addCellsShiftBottom(); say(true, 'InsertCellsAndShiftDown'); }
	if (o.kind === 'right') { R.addCellsShiftRight(); say(true, 'InsertCellsAndShiftRight'); }
	if (o.kind === 'up') { say(false, 'DeleteCellsAndShiftTop'); R.deleteCellsShiftUp(); }
	if (o.kind === 'left') { say(false, 'DeleteCellsAndShiftLeft'); R.deleteCellsShiftLeft(); }
};
// the visible rows go as the window takes them out: from the last block up, each with its lists (OFFICE-38)
const visible = (p, o) => p.S.sheets[0]._getNoHiddenRowsArr(o.at, o.at + o.n - 1).reverse().forEach(x => T.line(p, {row: true, add: false, at: x.start, n: x.stop - x.start + 1}));
const run = (p, o) => o.kind ? other(p, o) : o.excl ? visible(p, o) : T.line(p, {row: true, ...o});
const count = {right: 0, refused: 0, WRONG: 0, threw: 0}, by = {}, why = {};
let shown = 0;
const line = t => t.split('\n').slice(1).map(x => x.replace(/((?:[A-Z]\d+,)*[A-Z]\d+)/, m => { const all = m.split(','); return all.length > 3 ? `[${all.length} cells ${all.map(c => +c.slice(1)).sort((a, b) => a - b)[0]}..${all.map(c => +c.slice(1)).sort((a, b) => b - a)[0]}]` : m; })).join('; ');
const round = (name, all, mine, theirs, alone) => {
	const kind = name || mine.map(m => m.kind ? m.kind : m.excl ? 'visible rows out' : m.add ? 'in' : 'out').join('+') + (theirs ? ', a colleague' + (theirs.isBack ? ', taken back' : '') : '');
	const b = by[kind] = by[kind] || [0, 0, 0];
	try {
		const [A, B, late] = [0, 1, 2].map(T.make);
		for (const p of [A, B, late]) put(p, all);
		const start = page(B), sent = [], pass = (to, s) => { sent.push(...s); to.get(s); };
		if (start !== counted(all, null)) throw new Error('the trial itself: ' + start + '\n---\n' + counted(all, null));
		const cells = all.isFull && grid(B);
		pass(A, B.act(() => mine.forEach(o => run(B, o))));
		if (theirs) pass(B, A.act(() => run(A, theirs)));
		let isBack = false;
		if (theirs && theirs.isBack) { const s = A.undo(); isBack = s.length > 0; pass(B, s); }      // the colleague takes it back
		const before = page(B), u = B.undo();
		pass(A, u);
		late.get(sent);
		const look = t => seen(t, !theirs || !u.length), want = look(u.length ? counted(all, isBack ? null : alone) : before), bad = [['mine', look(page(B))], ['theirs', look(page(A))], ['late', look(page(late))]].filter(x => x[1] !== want);
		if (all.isFull && u.length) for (const [n, p] of [['cells of mine', B], ['cells of theirs', A], ['cells, late', late]]) if (grid(p) !== cells) bad.push([n, page(p)]);
		const res = bad.length ? 'WRONG' : u.length ? 'right' : 'refused';
		count[res]++;
		b[res === 'right' ? 0 : res === 'refused' ? 1 : 2]++;
		if (res === 'refused') { const r = (B.log.slice(-1)[0] || '?').replace('undoOwnStep refused: ', '').slice(0, 60); why[r] = (why[r] || 0) + 1; }
		if (name || (bad.length && shown++ < +show)) console.log(`${res.padEnd(7)} ${kind}${bad.length ? ' for ' + bad.map(x => x[0]) + ' ' + JSON.stringify({mine, theirs}) + '\n   right ' + line(want) + (want.split('\n')[0] === bad[0][1].split('\n')[0] ? '' : ' (values differ)') + '\n   is    ' + line(bad[0][1]) : ''}`);
	} catch (e) {
		count.threw++;
		if (shown++ < +show) console.log('threw', kind, String(e.stack).slice(0, 900));
	}
};
const rule = (a, b, text = '$A$1>0', c = 2) => ({kind: 'rule', c1: c, c2: c, text, blocks: [[a - 1, b - 1]]}), area = (kind, a, b, c = 4) => ({kind, c1: c, c2: c + 1, blocks: [[a - 1, b - 1]]});
const rowsOut = (...rows) => rows.map(r => ({at: r - 1, n: 1, add: false})), far = {at: 49, n: 1, add: true}, hide = (...pairs) => pairs.flatMap(([a, b]) => Array.from({length: b - a + 1}, (x, i) => a - 1 + i));
for (const [who, theirs, alone] of [['', null, null], [', a colleague\'s row far below', {...far, at: 40}, 'below']]) {
	for (const [name, items, hidden, mine] of [
		['the visible rows 3 to 15 of a rule', [rule(2, 20)], hide([5, 7], [11, 13]), [{at: 2, n: 13, add: false, excl: true}]],
		['rows 15, 10 and 5 of a rule', [rule(2, 20)], [], rowsOut(15, 10, 5)],
		['rows 20 and 2, both ends of a rule', [rule(2, 20)], [], rowsOut(20, 2)],
		['rows 20 and 2, both ends of merged cells', [area('merged', 2, 20)], [], rowsOut(20, 2)],
		['rows 15, 10 and 5 of merged cells', [area('merged', 2, 20)], [], rowsOut(15, 10, 5)],
		['rows 20 and 2, both ends of a link', [area('link', 2, 20)], [], rowsOut(20, 2)],
		['a rule, merged cells and a link that go away in the second block', [rule(9, 10), area('merged', 9, 10), area('link', 9, 10, 7)], [], [{at: 14, n: 3, add: false}, {at: 7, n: 4, add: false}]],
		['a row in above, then the last row out', [rule(6, 12), area('merged', 6, 12)], [], [{at: 1, n: 1, add: true}, {at: 12, n: 1, add: false}]]]) {
		const gone = mine.reduce((n, o) => n + (o.add ? -o.n : o.excl ? Array.from({length: o.n}, (x, i) => o.at + i).filter(r => !hidden.includes(r)).length : o.n), 0);
		round(name + who, {items, hidden}, mine, theirs, alone && {...theirs, at: theirs.at + gone});
	}
}
{
	const cut = {kind: 'cut', r1: 24, r2: 30, c1: 8, c2: 12, dr: -2, dc: 4, to: 0}, out = (c1, c2) => ({kind: 'columns', r1: 0, r2: 0, c1, c2, add: false}), parts = {...rule(20, 25, 'TRUE', 8), c2: 9, blocks: [[19, 24], [28, 33]]};
	round('cells of a rule cut, then columns out before it', {items: [parts], hidden: [], isFull: true}, [cut, out(4, 5)], null, null);
	round('a column of a rule out, cells cut, two more columns out', {items: [parts], hidden: [], isFull: true}, [out(9, 9), cut, out(8, 9)], null, null);
	for (const kind of ['merged', 'link'])
		round('cells of a ' + kind + ' area cut, then taken out there', {items: [area(kind, 13, 14, 8)], hidden: [], isFull: true},
			[{...cut, r1: 12, r2: 14, c2: 9, dr: 2, dc: -4}, {kind: 'up', r1: 12, r2: 18, c1: 1, c2: 5, to: 0}], null, null);
	round('all cells of a rule cut, then taken out there', {items: [rule(20, 25, 'TRUE', 8)], hidden: [], isFull: true}, [{...cut, r1: 19, c2: 8}, out(12, 12)], null, null);
}
if (withLists) {
	const p = T.make(), s = p.S.sheets[0], hidden = [4, 6, 9];                  // rows 5, 7 and 10 of a list on D2:D12; 3 to 11 chosen
	T.val(p.S, s, ['D2:D12'], '"x,y"');
	hidden.forEach(r => s.setRowHidden(true, r, r));
	p.S.start();
	p.act(() => visible(p, {at: 2, n: 9}));
	const got = s.dataValidations.elems.map(v => boxesOf(v.ranges)).join(' | '), right = 'D2,D3,D4,D5,D6';      // rows 2, 5, 7, 10 and 12 are left
	console.log(got === right ? 'right  ' : 'WRONG  ', 'a list keeps its hidden rows', got === right ? '' : got + ', right is ' + right);
	count[got === right ? 'right' : 'WRONG']++;
}
for (let k = 0; k < +rounds; k++) {
	const items = [], used = {};
	for (let n = 2 + rnd(4); n > 0; n--) {
		const kind = pick(['rule', 'rule', 'merged', 'link', ...(withLists ? ['list'] : [])]), c = 2 + 3 * n, a = 1 + rnd(24), b = a + pick([0, 1, 2, 5, 12]), blocks = [[a, b]];
		if ((kind === 'rule' || kind === 'list') && !rnd(3)) blocks.push([b + 2 + rnd(3), b + 6 + rnd(4)]);
		items.push({kind, c1: c, c2: c + (kind === 'merged' ? 1 : rnd(2)), blocks, text: kind === 'rule' ? pick(['TRUE', '$A$56>0']) : '$B$52'});
		if (kind === 'merged' && a === b && !rnd(2)) items[items.length - 1].blocks = [[a, a + 1]];
		if (kind === 'merged' || kind === 'link') if (rnd(2)) items.push({kind, c1: c, c2: items[items.length - 1].c2, blocks: [[blocks[0][1] + 3, blocks[0][1] + 3 + rnd(4)]]});
	}
	const hidden = [], mine = [], isFiltered = rnd(2) > 0, names = Array.from({length: N + 100}, (x, i) => i);
	if (!rnd(3)) {
		const steps = Array.from({length: 1 + rnd(3)}, () => {
			const kind = pick(['up', 'up', 'left', 'left', 'down', 'right', 'cut', 'cut', 'columns', 'rows']), r1 = rnd(30), r2 = r1 + rnd(8), c1 = 1 + rnd(18), c2 = c1 + rnd(5);
			if (kind === 'rows') return {at: r1, n: 1 + rnd(3), add: rnd(3) === 0};
			return {kind, r1, r2, c1, c2, add: !rnd(3), dr: rnd(12) - Math.min(5, r1), dc: rnd(9) - Math.min(4, c1), to: rnd(4) ? 0 : 1};
		});
		if (steps.some(o => o.kind === 'cut' && !o.dr && !o.dc && !o.to)) { k--; continue; }
		round('', {items, hidden: [], isFull: true}, steps, null, null);
		continue;
	}
	const at = rnd(12), n = 6 + rnd(18);
	if (isFiltered) { for (let r = at; r < at + n; r++) if (rnd(3) === 0) hidden.push(r); mine.push({at, n, add: false, excl: true}); }
	else for (let i = 1 + rnd(4), a = 34; i > 0 && a > 1; i--) { a -= 1 + rnd(12); if (a < 0) break; const add = !rnd(6); mine.push({at: a, n: 1 + rnd(3), add}); }
	if (!mine.length) { k--; continue; }
	// the names of the rows after my step
	let left = names.slice();
	mine.forEach(o => { if (o.excl) left = left.filter(r => r < at || r >= at + n || hidden.includes(r)); else if (o.add) left.splice(o.at, 0, ...Array(o.n).fill(null)); else left.splice(o.at, o.n); });
	let theirs = null, alone = null;
	if (rnd(3)) {
		theirs = {at: rnd(46), n: 1 + rnd(2), add: rnd(2) > 0, isBack: !rnd(3)};
		const [a, b] = [theirs.at - 1, theirs.at + (theirs.add ? 0 : theirs.n)], part = left.slice(Math.max(a, 0), b + 1);
		if (part.includes(null) || part.some((r, i) => i && r !== part[i - 1] + 1) || (a < 0 && left[0] !== 0)) { k--; continue; }       // not beside something of mine
		if (!theirs.add && left.slice(theirs.at, theirs.at + theirs.n).some(r => r === 51 || r === 55)) { k--; continue; }
		alone = {...theirs, at: left[theirs.at]};
		// a colleague may take the last row of something: then it is gone for everybody
	}
	round('', {items, hidden}, mine, theirs, alone);
}
console.log(JSON.stringify(count), JSON.stringify(why));
if (+rounds) console.log('right/refused/wrong:', Object.entries(by).filter(([k]) => !/ (of|above|that) /.test(k)).map(([k, v]) => k + ' ' + v.join('/')).join('; '));
process.exit(count.WRONG + count.threw ? 1 : 0);
