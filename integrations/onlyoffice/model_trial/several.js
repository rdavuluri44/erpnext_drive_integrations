// Several undos in a row, with a colleague in between: rows and columns, also at the edges of mine, merging, unmerging, typing and cutting (within a sheet and to the other one), on two sheets.
// Compared: values, merged cells, links, coloured rules, notes, sums (also on the other sheet) and names.
// After each undo both pages are as if the steps taken back had never been done, or, when it is refused, as they were before it.
// What is right is counted here by the names of the rows and columns, with no code of the editor. There is no redo after an undo with several people (the
// editor empties that list), so the step is done again instead, and taken back again.
// node several.js TREE [ROUNDS] [SEED,SEED...] [SHOW]: so many random rounds for each seed; a seed that once found something stays in the workflow's list
const [, , tree, rounds = 40, seed = 1, show = 3] = process.argv;
const T = require('./pages.js')(tree);
let q = 1;
const rnd = n => (q = (q * 48271) % 2147483647) % n, pick = a => a[rnd(a.length)], ROWS = 24, COLS = 16, L = i => String.fromCharCode(65 + i);
const copy = x => JSON.parse(JSON.stringify(x));

const hits = (b, x) => x.boxes.some(o => o[0] <= b[2] && b[0] <= o[2] && o[1] <= b[3] && b[1] <= o[3]);
const isRef = x => x.kind === 'sum' || x.kind === 'name', isArea = x => !isRef(x) && x.kind !== 'note';
// ---- the sheet as it should be: names in their order, areas in places, values by names
const world = all => all.map((items, s) => {
	const vals = {}, rows = Array.from({length: ROWS + 20}, (x, i) => 'r' + i), cols = Array.from({length: COLS + 10}, (x, i) => 'c' + i);
	for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) vals['r' + r + ' c' + c] = 'v' + s + '-' + r + '-' + c;
	return {rows, cols, vals, items: copy(items).map(x => ({...x, home: s}))};       // home: a sum and a name are listed there, wherever they look
});
const shifted = (a, b, o) => {                    // the first and the last line of an area after lines have come (at, n) or gone (at, 1)
	if (o.add) return a >= o.at ? [a + o.n, b + o.n] : b >= o.at ? [a, b + o.n] : [a, b];
	if (a === b && a === o.at) return null;
	return [a > o.at ? a - 1 : a, b >= o.at ? b - 1 : b];
};
const lines = (w, isRow, o) => {
	w.items.forEach(x => {
		x.boxes = x.boxes.map(b => {
			const s = isRow ? shifted(b[0], b[2], o) : shifted(b[1], b[3], o);
			return s && (isRow ? [s[0], b[1], s[1], b[3]] : [b[0], s[0], b[2], s[1]]);
		}).filter(Boolean);
	});
	w.items = w.items.filter(x => x.boxes.length || isRef(x));             // a formula or a name stays, as #REF!
};
// what a formula or a name still looks at when cells are pasted over a whole side of its area, or over all of it (Excel LTSC 2021 and ONLYOFFICE alike, 1 January 2027).
// The side goes only when the cells reach beyond it; where they end with it the editor leaves the area whole (parserFormula.shiftCells, untouched). Excel was not asked about that
const left = (b, t) => [0, 1].reduce((b, i) => !b || t[1 - i] > b[1 - i] || t[3 - i] < b[3 - i] || t[i] > b[i + 2] || t[i + 2] < b[i] ? b : t[i] <= b[i] && t[i + 2] >= b[i + 2] ? null :
	t[i] < b[i] ? b.map((x, k) => k === i ? t[i + 2] + 1 : x) : t[i + 2] > b[i + 2] ? b.map((x, k) => k === i + 2 ? t[i] - 1 : x) : b, b);
const without = (b, t) => t[0] > b[2] || t[2] < b[0] || t[1] > b[3] || t[3] < b[1] ? [b] : [[b[0], b[1], t[0] - 1, b[3]], [t[2] + 1, b[1], b[2], b[3]],
	[Math.max(b[0], t[0]), b[1], Math.min(b[2], t[2]), t[1] - 1], [Math.max(b[0], t[0]), t[3] + 1, Math.min(b[2], t[2]), b[3]]].filter(x => x[0] <= x[2] && x[1] <= x[3]);
// false: there is no right answer for it by names (a row that it needs is not there)
const apply = (all, o, isAfter) => {
	const w = all[o.sheet], names = o.isRow ? w.rows : w.cols;
	if (o.kind === 'out') {
		for (const name of o.names) {
			const at = names.indexOf(name);
			if (at < 0) continue;
			lines(w, o.isRow, {add: false, at});
			names.splice(at, 1);
			Object.keys(w.vals).forEach(k => k.split(' ')[o.isRow ? 0 : 1] === name && delete w.vals[k]);
		}
		return true;
	}
	if (o.kind === 'in') {
		const above = o.above.filter(x => names.includes(x)).pop(), below = o.below.find(x => names.includes(x));
		const at = isAfter ? names.indexOf(below) : above === undefined ? 0 : names.indexOf(above) + 1;
		lines(w, o.isRow, {add: true, at, n: o.names.length});
		names.splice(at, 0, ...o.names);
		return true;
	}
	if (o.kind === 'type') {
		if (!w.rows.includes(o.cell.split(' ')[0]) || !w.cols.includes(o.cell.split(' ')[1])) return false;
		w.vals[o.cell] = o.text;
		return true;
	}
	if (o.kind === 'unmerge') { all.forEach(one => { one.items = one.items.filter(x => x.id !== o.id); }); return true; }      // it can be on the other sheet again, its cut taken back
	const box = [w.rows.indexOf(o.names[0]), w.cols.indexOf(o.names[1]), w.rows.indexOf(o.names[2]), w.cols.indexOf(o.names[3])];
	if (box.includes(-1)) return false;
	if (o.kind === 'merge') { w.items.push({id: o.id, kind: 'merged', boxes: [box]}); return true; }
	// cut: whole areas only, to cells where nothing stands
	if (box[2] - box[0] !== o.size[0] || box[3] - box[1] !== o.size[1]) return false;
	const there = all[o.toSheet], to = [there.rows.indexOf(o.to[0]), there.cols.indexOf(o.to[1])], [dr, dc] = [to[0] - box[0], to[1] - box[1]], moved = {};
	if (to.includes(-1)) return false;
	const goes = b => b[0] >= box[0] && b[2] <= box[2] && b[1] >= box[1] && b[3] <= box[3], leaves = [];
	const end = [box[0] + dr, box[1] + dc, box[2] + dr, box[3] + dc], stays = there.items.filter(x => isRef(x) && !(there === w && x.boxes.some(goes)));      // what looks at the place loses what is pasted over, also on the other sheet
	stays.forEach(x => { x.boxes = x.boxes.map(b => left(b, end)).filter(Boolean); });
	// patch 45: cells cut on the same sheet take nothing out of a rule; cells from another sheet that has rules do, as in Excel. What is left of it is kept in up to four parts
	if (there !== w && w.items.some(x => x.kind === 'rule')) there.items.filter(x => x.kind === 'rule').forEach(x => { x.boxes = x.boxes.flatMap(b => there === w && goes(b) ? [b] : without(b, end)); });
	// a note and merged cells there are gone, and a link that lies under it altogether; one that sticks out stays whole. Merged cells that stick out the window refuses
	there.items = there.items.filter(x => x.kind === 'rule' ? x.boxes.length : isRef(x) || there === w && x.boxes.some(goes) || !hits(end, x) || x.kind === 'link' && without(x.boxes[0], end).length > 0);
	for (const x of w.items) {
		if (!x.boxes.some(goes)) continue;
		if (there !== w && x.kind === 'rule') {      // the editor leaves a rule where it is and puts one like it on the other sheet
			there.items.push({id: 'copy', kind: 'rule', home: o.toSheet, boxes: x.boxes.filter(goes).map(b => [b[0] + dr, b[1] + dc, b[2] + dr, b[3] + dc])});
			continue;
		}
		if (there !== w && !x.boxes.every(goes)) return false;
		x.boxes = x.boxes.map(b => goes(b) ? [b[0] + dr, b[1] + dc, b[2] + dr, b[3] + dc] : b);
		leaves.push(x);
	}
	if (there !== w) { w.items = w.items.filter(x => !leaves.includes(x)); there.items.push(...leaves); }
	for (let r = box[0]; r <= box[2]; r++) for (let c = box[1]; c <= box[3]; c++) {
		const k = w.rows[r] + ' ' + w.cols[c];
		moved[there.rows[r + dr] + ' ' + there.cols[c + dc]] = w.vals[k];
		delete w.vals[k];
	}
	Object.keys(moved).forEach(k => { if (moved[k] === undefined) delete there.vals[k]; else there.vals[k] = moved[k]; });
	return true;
};
const isOver = all => all.some(w => w.items.some((x, i) => w.items.some((y, k) => k < i && x.kind === 'merged' && y.kind === 'merged' &&
	x.boxes[0][0] <= y.boxes[0][2] && y.boxes[0][0] <= x.boxes[0][2] && x.boxes[0][1] <= y.boxes[0][3] && y.boxes[0][1] <= x.boxes[0][3])));
const cellsOf = boxes => {
	const res = new Set();
	boxes.forEach(b => { for (let r = b[0]; r <= b[2]; r++) for (let c = b[1]; c <= b[3]; c++) res.add(L(c) + (r + 1)); });
	return [...res].sort().join();
};
const name = b => L(b[1]) + (b[0] + 1) + (b.length < 3 || b[0] === b[2] && b[1] === b[3] ? '' : ':' + L(b[3]) + (b[2] + 1));
const refOf = (s, b) => b ? 'Sheet' + (s + 1) + '!' + name(b) : '#REF!';
const said = all => all.map((w, s) => {
	const vals = Object.keys(w.vals).map(k => { const [r, c] = k.split(' '); return L(w.cols.indexOf(c)) + (w.rows.indexOf(r) + 1) + '=' + w.vals[k]; }).sort();
	const isThere = x => x.kind !== 'sum' || all[x.host].rows.includes(x.cell[0]) && all[x.host].cols.includes(x.cell[1]);      // a sum goes with its own row
	const listed = w.items.filter(x => !isRef(x)).map(x => [x, s]).concat(all.flatMap((o, n) => o.items.filter(x => isRef(x) && x.home === s).map(x => [x, n]))).filter(([x]) => isThere(x));
	return 'sheet ' + s + ' ' + listed.map(([x, n]) => x.kind === 'rule' ? x.id + ' ' + cellsOf(x.boxes) : x.kind === 'note' ? 'note ' + x.id + ' ' + name(x.boxes[0]) : x.kind === 'name' ? 'name ' + x.id + ' ' + refOf(n, x.boxes[0]) :
		x.kind === 'sum' ? 'sum ' + x.id + ' in ' + L(all[x.host].cols.indexOf(x.cell[1])) + (all[x.host].rows.indexOf(x.cell[0]) + 1) + ' ' + refOf(n, x.boxes[0]) : x.kind + ' ' + name(x.boxes[0]) + (x.kind === 'link' ? ' ' + x.id : '')).sort().join('; ') + '\n' + vals.join();
}).join('\n');

// ---- the editor's page
const put = (p, all) => {
	const {X, A, wb} = p.S;
	// the window's part for the notes, which also moves them when rows of a colleague arrive
	p.views = p.S.sheets.map(s => {
		const view = {model: s, workbook: {StartAction() {}, FinalizeAction() {}}, draw() {}, shiftCellWatches() {}, _getFreezePaneOffset() {}, getId: () => s.getId(),
			traceDependentsManager: {clearAll() {}}, collaborativeEditing: {getLockInfo() {}, lock: (what, then) => then(true)}};
		view.cellCommentator = new X.CCellCommentator(view);
		view.cellCommentator.drawCommentCells = () => {};
		view.cellCommentator.updateAreaComment = v => {              // where its window stands is recorded and sent too
			const last = v.coords && v.coords.clone();
			v.coords = new X.asc_CCommentCoords();
			v.coords.nRow = v.nRow; v.coords.nCol = v.nCol;
			p.S.C.History.Add(X.g_oUndoRedoComment, p.S.H.historyitem_Comment_Coords, s.getId(), null, new X.UndoRedoData_FromTo(last, v.coords.clone()));
		};
		return view;
	});
	const window = A.editor.wb, find = id => p.views.find(v => v.getId() === id);
	A.editor.wb = new Proxy(window, {get: (t, k) => k === 'getWorksheetById' ? find : t[k]});
	all.forEach((items, n) => {
		const s = p.S.sheets[n], range = b => new A.Range(b[1], b[0], b[3], b[2]);
		for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) s.getRange3(r, c, r, c).setValue('v' + n + '-' + r + '-' + c);
		items.forEach(o => {
			if (o.kind === 'rule') {
				const v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF();
				v.ranges = o.boxes.map(range); f.Text = 'TRUE'; v.type = A.ECfType.expression; v.aRuleElements.push(f); v.id = o.id;
				s.addCFRule(v);
			} else if (o.kind === 'note') {
				const v = new A.asc_CCommentData();
				v.nRow = o.boxes[0][0]; v.nCol = o.boxes[0][1]; v.bDocument = false; v.nId = v.sGuid = o.id; v.sText = o.id;
				v.coords = new X.asc_CCommentCoords();
				v.coords.nRow = v.nRow; v.coords.nCol = v.nCol;
				s.aComments.push(v);
			} else if (o.kind === 'name') wb.dependencyFormulas.addDefName(o.id, 'Sheet' + (n + 1) + '!' + name(o.boxes[0]).replace(/([A-Z]+)(\d+)/g, '$$$1$$$2'), null, false);
			else if (o.kind === 'sum') p.S.sheets[o.host].getRange2(L(+o.cell[1].slice(1)) + (+o.cell[0].slice(1) + 1)).setValue('=SUM(' + (o.host === n ? '' : 'Sheet' + (n + 1) + '!') + name(o.boxes[0]) + ')');
			else if (o.kind === 'merged') s.mergeManager.add(range(o.boxes[0]), 1);
			else { const h = new X.Hyperlink(), b = o.boxes[0]; h.Hyperlink = 'http://example.com/' + o.id; h.Ref = s.getRange3(b[0], b[1], b[2], b[3]); s.hyperlinkManager.add(range(b), h); }
		});
	});
	p.rules = all.flatMap(items => items.filter(x => x.kind === 'rule').map(x => x.id));
	p.names = all.flatMap((items, sheet) => items.filter(x => x.kind === 'name').map(x => ({id: x.id, sheet})));
	p.sums = all.flatMap((items, sheet) => items.filter(x => x.kind === 'sum').map(x => ({id: x.id, sheet, host: x.host, order: +x.cell[1].slice(1) - 20})));
	p.S.sums = (t, c) => { let n = 0; t.getRange3(0, 0, 60, c.nCol)._foreachNoEmpty(o => { if (o.isFormula() && o.nCol < c.nCol) n++; }); return n; };      // they stand side by side in one row, which comes up when rows above it are deleted
	p.S.start();
};
const seen = p => all2(p).join('\n');
const all2 = p => [0, 1].map(n => {
	const {A} = p.S, s = p.S.sheets[n], every = new A.Range(0, 0, 60, 200), box = b => [b.r1, b.c1, b.r2, b.c2], items = [], vals = [];
	Object.values(s.aConditionalFormattingRules || {}).forEach(v => items.push((p.rules.includes(v.id) ? v.id : 'copy') + ' ' + cellsOf(v.ranges.map(box))));
	s.mergeManager.get(every).all.forEach(e => items.push('merged ' + name(box(e.bbox))));
	s.hyperlinkManager.get(every).all.forEach(e => items.push('link ' + name(box(e.bbox)) + ' ' + e.data.Hyperlink.split('/').pop()));
	// a note that lost the place of its window is still shown. WriteComments (cell/model/Serialize.js) leaves out a note without one; in the editor itself the note was in the
	// server's saved file in all six cases of `undo_trial.py noteplace`, with the untouched script too (run 53094051388). Only here, in the model, is it counted apart
	s.aComments.forEach(v => items.push('note ' + v.sText + ' ' + L(v.nCol) + (v.nRow + 1) + (v.coords && v.coords.isValid() ? '' : ' without its place')));
	const plain = (t, own) => /#REF!/.test(t) ? '#REF!' : (/!/.test(t) ? '' : 'Sheet' + (own + 1) + '!') + t.replace(/[$']/g, '').replace(/^(.*!)?([A-Z]+\d+):\2$/, '$1$2');
	p.names.filter(x => x.sheet === n).forEach(x => items.push('name ' + x.id + ' ' + plain(p.S.wb.dependencyFormulas.getDefNameByName(x.id, null).ref, n)));
	// a sum stands with the sheet that it looks at; which one it is, its own number in the list of sums says
	p.S.sheets.forEach((t, own) => t.getRange3(0, 0, 60, 60)._foreachNoEmpty(c => {
		if (!c.isFormula()) return;
		const x = p.sums.find(x => x.host === own && x.order === p.S.sums(t, c));
		if (x && x.sheet === n) items.push('sum ' + x.id + ' in ' + L(c.nCol) + (c.nRow + 1) + ' ' + plain(c.getFormula().replace(/^=?SUM\((.*)\)$/, '$1'), own));
	}));
	s.getRange3(0, 0, 90, 60)._foreachNoEmpty(c => { if (c.isFormula()) return; const v = c.getValue(); if (v) vals.push(L(c.nCol) + (c.nRow + 1) + '=' + v); });
	return 'sheet ' + n + ' ' + items.sort().join('; ') + '\n' + vals.sort().join();
});
const fromTo = (p, {box: b, by}) => [[0, 0], by].map(([r, c]) => new p.S.A.Range(b[1] + c, b[0] + r, b[3] + c, b[2] + r));
const run = (p, o) => {
	const {A} = p.S, s = p.S.sheets[o.sheet], b = o.box;
	if (o.kind === 'in' || o.kind === 'out') {
		const I = A.c_oAscInsertOptions, D = A.c_oAscDeleteOptions, isIn = o.kind === 'in', last = o.at + o.names.length - 1;
		const notes = () => p.views[o.sheet].cellCommentator.updateCommentsDependencies(isIn, isIn ? (o.isRow ? I.InsertRows : I.InsertColumns) : o.isRow ? D.DeleteRows : D.DeleteColumns,
			o.isRow ? new A.Range(0, o.at, p.S.C.gc_nMaxCol0, last) : new A.Range(o.at, 0, last, p.S.C.gc_nMaxRow0));
		if (!isIn) notes();                    // in this order in the window
		T.line(p, {row: o.isRow, add: isIn, at: o.at, n: o.names.length}, o.sheet);
		if (isIn) notes();
		p.views[o.sheet].cellCommentator.updateAreaComments();      // so does changeWorksheet of the window: every note's place is recorded anew
		return;
	}
	if (o.kind === 'type') return s.getRange3(b[0], b[1], b[0], b[1]).setValue(o.text);
	if (o.kind === 'merge') return s.mergeManager.add(new A.Range(b[1], b[0], b[3], b[2]), 1);
	if (o.kind === 'unmerge') return s.mergeManager.get(new A.Range(b[1], b[0], b[3], b[2])).inner.forEach(e => s.mergeManager.removeElement(e));
	const [from, to] = fromTo(p, o);
	s._moveRange(from, to, false, p.S.sheets[o.toSheet]);
	p.views[o.sheet].cellCommentator.moveRangeComments(from, to, false, o.toSheet === o.sheet ? undefined : p.views[o.toSheet]);
};
let made = 0;
// what somebody does now, with the names it means
const mean = (now, o) => {
	const w = now[o.sheet], names = o.isRow ? w.rows : w.cols, b = o.box;
	if (o.kind === 'in') return {...o, names: Array.from({length: o.n}, () => 'new' + made++), above: names.slice(0, o.at), below: names.slice(o.at)};
	if (o.kind === 'out') return {...o, names: names.slice(o.at, o.at + o.n)};
	if (o.kind === 'type') return {...o, cell: w.rows[b[0]] + ' ' + w.cols[b[1]]};
	if (o.kind === 'unmerge') { const x = w.items.find(x => x.kind === 'merged' && name(x.boxes[0]) === name(b)); return {...o, id: x && x.id}; }
	const res = {...o, names: [w.rows[b[0]], w.cols[b[1]], w.rows[b[2]], w.cols[b[3]]]};
	return o.kind === 'merge' ? {...res, id: 'm' + made++} : {...res, size: [b[2] - b[0], b[3] - b[1]], to: [now[o.toSheet].rows[b[0] + o.by[0]], now[o.toSheet].cols[b[1] + o.by[1]]],
		from: [w.rows.slice(b[0], b[2] + 1), w.cols.slice(b[1], b[3] + 1)], there: [now[o.toSheet].rows.slice(b[0] + o.by[0], b[2] + o.by[0] + 1), now[o.toSheet].cols.slice(b[1] + o.by[1], b[3] + o.by[1] + 1)]};
};

// what was done to cells that had been cut there belongs to those cells: when the cut is taken back it goes with them. null: it was done to a part of them
// and to cells beside them
const asBefore = (o, cut) => {
	if (o.sheet !== cut.toSheet || !['type', 'merge', 'cut'].includes(o.kind)) return o;
	const back = (r, c) => { const i = cut.there[0].indexOf(r), k = cut.there[1].indexOf(c); return i < 0 || k < 0 ? null : [cut.from[0][i], cut.from[1][k]]; };
	if (o.kind === 'type') { const at = back(...o.cell.split(' ')); return at ? {...o, sheet: cut.sheet, cell: at.join(' ')} : o; }
	const a = back(o.names[0], o.names[1]), b = back(o.names[2], o.names[3]);
	if (a && b) return {...o, sheet: cut.sheet, names: [...a, ...b]};
	return a || b ? null : o;
};

// what one state has that the other lacks, sheet by sheet: first what stands on it, then its values
const unlike = (x, y) => x.split('\n').flatMap((line, i) => {
	const [has, wants] = [line, y.split('\n')[i] || ''].map(t => t.replace(/^sheet \d /, '').split(i % 2 ? ',' : '; ')), where = 'sheet ' + (i >> 1) + ' ';
	return has.filter(v => !wants.includes(v)).map(v => where + 'has ' + v).concat(wants.filter(v => !has.includes(v)).map(v => where + 'lacks ' + v));
}).slice(0, 12).join(', ') || 'right';
const count = {right: 0, refused: 0, WRONG: 0, threw: 0, 'no right answer': 0, 'left out: issue 4065': 0, 'left out: a note without its place': 0, 'left out: a step that the window refuses': 0}, why = {};
let shown = 0, alone = [0, 0];
// plan: steps in their order, {mine, ops: [...] or a function of the sheet now}; then `undos` undos, and the last step once more
// A row or column step that is taken back leaves the places of the notes' windows where the step had put them; when a note then goes and comes back, the other person's has none.
// The untouched editor does that too, with one person's undo and the next, so such a round ends here under its own name: only when nothing else differs
const PLACE = {};
const placed = t => t.replace(/ without its place/g, '');
const isPlaceOnly = (got, right) => got.some(t => t !== placed(t)) && got.every(t => placed(t) === right);
const round = (title, items, plan, undos, isAgain) => {
	const does = [];
	let now = world(items);
	try {
		const [A, B, late] = [0, 1, 2].map(T.make), sent = [], log = [];      // log: {mine, ops, isUndone}
		for (const p of [A, B, late]) put(p, items);
		if (seen(B) !== said(now)) throw new Error('the trial itself: ' + seen(B) + '\n---\n' + said(now));
		const doStep = step => {
			const ops = [], me = step.mine ? B : A, you = step.mine ? A : B;
			const list = typeof step.ops === 'function' ? step.ops(now) : step.ops;
			if (!list || !list.length) return;
			// pasted over a part of merged cells: the window says that it cannot (moveRangeHandle, CannotMoveRange), so nobody has done it
			if (list.some(o => o.kind === 'cut' && me.S.sheets[o.sheet]._prepareMoveRange(...fromTo(me, o), me.S.sheets[o.toSheet]) === -2)) return void count['left out: a step that the window refuses']++;
			const s = me.act(() => list.forEach(o => { const m = mean(now, o); run(me, m); apply(now, m); ops.push(m); }));
			sent.push(...s);
			const mine = log.filter(x => x.mine && !x.isUndone && !x.isGivenUp);
			if (!step.mine && mine.length && does.length % 2) {          // I press undo while the step is on its way to me: refused, and nothing may stay behind
				const before = seen(B);
				does.push('undo without a lock');
				if (!B.denied()) mine.pop().isGivenUp = true;
				if (seen(B) !== before) throw new Error('an undo without its locks has changed the page');
			}
			you.get(s);
			log.push({mine: step.mine, ops});
			does.push((step.mine ? 'I: ' : 'colleague: ') + ops.map(o => [o.sheet ? 'sheet 2' : '', o.kind, o.kind === 'in' || o.kind === 'out' ? (o.isRow ? 'rows ' + (o.at + 1) : 'columns ' + L(o.at)) + ' ' + o.names.length : name(o.box), o.by ? 'by ' + o.by : ''].filter(Boolean).join(' ')).join(', '));
			// a part of a rule whose rows are all deleted keeps its cells: ONLYOFFICE's own (DocumentServer issue 4065), before any undo
			const bare = t => t.replace(/i\d+ [A-Z]\d[^;\n]*(; )?/g, '').replace(/; \n/g, '\n');
			if (seen(B) !== said(now) && seen(B) === seen(A) && bare(seen(B)) === bare(said(now)) && ops.some(o => o.kind === 'out')) throw null;
			if (isPlaceOnly([seen(B), seen(A)], said(now))) throw PLACE;
			if (seen(B) !== said(now) || seen(A) !== said(now)) throw new Error('the steps themselves differ. I: ' + unlike(seen(B), said(now)) + '. The colleague: ' + unlike(seen(A), said(now)) + '. At first: ' + JSON.stringify(items));
		};
		const worlds = () => {                 // without the steps taken back; a row put in just where one of mine came back can stand on either side
			const ins = log.flatMap(x => x.isUndone ? [] : x.ops.filter(o => o.kind === 'in')), res = [];
			for (let bits = 0; bits < 1 << Math.min(ins.length, 6); bits++) {
				const w = world(items);
				const isRight = log.every((x, i) => x.isUndone || x.ops.every(o => {
					const cuts = log.slice(0, i).filter(y => y.isUndone).flatMap(y => y.ops).filter(y => y.kind === 'cut').reverse();
					const it = cuts.reduce((it, cut) => it && asBefore(it, cut), o);
					return it && apply(w, it, !!(bits >> ins.indexOf(o) & 1));
				}));
				if (isRight && !isOver(w)) res.push(w);
			}
			return res;
		};
		const takeBack = (me = B, you = A) => {
			const step = me === B ? open.pop() : log.filter(x => !x.mine && !x.isUndone).pop(), before = seen(B), isAlone = !log.some((x, i) => !x.isUndone && i > log.indexOf(step));
			const u = me.undo();
			sent.push(...u);
			you.get(u);
			does.push((me === B ? '' : 'colleague: ') + (u.length ? 'undo' : 'undo refused'));
			if (isAlone) alone[u.length ? 0 : 1]++;
			if (u.length) step.isUndone = true;
			else { const r = (me.log.slice(-1)[0] || '?').replace('undoOwnStep refused: ', '').slice(0, 70); why[r] = (why[r] || 0) + 1; }
			const all = u.length ? worlds() : [], right = u.length ? all.map(said) : [before], got = [seen(B), seen(A)];
			if (right.some(t => isPlaceOnly(got, t))) throw PLACE;
			const res = !right.length ? (got[0] === got[1] ? 'no right answer' : 'WRONG') : right.includes(got[0]) && got[0] === got[1] ? (u.length ? 'right' : 'refused') : 'WRONG';
			count[res]++;
			now = all[right.indexOf(got[0])] || now;
			if (isAlone && !u.length && !title && shown++ < +show) console.log('refused, and nothing was done since:', does.join(' / '), JSON.stringify(items), Object.keys(why).pop());
			if (title || ((res === 'WRONG' || res === 'no right answer') && shown++ < +show)) {
				console.log(res.padEnd(7), title, does.join(' / '));
				if (res === 'WRONG' || res === 'no right answer') {
					const [g, w] = [got[0], right[0] || '-'].map(t => t.split('\n').map((x, i) => i % 2 ? '' : x).filter(Boolean).join(' '));
					console.log('   is    ' + g + '\n   right ' + w + (got[0] === got[1] ? '' : '\n   the colleague has something else') + (g === w ? '\n   differs: ' + unlike(got[0], right[0] || '-') + ' | the colleague: ' + unlike(got[1], right[0] || '-') : ''));
				}
			}
			return res;
		};
		let open = [];
		for (const step of plan) {
			if (!step.isBack) doStep(step);
			else if (log.some(x => !x.mine && !x.isUndone) && takeBack(A, B) === 'WRONG') return;
		}
		open = log.filter(x => x.mine && !x.isGivenUp);
		for (let i = 0; i < undos && open.length; i++) if (takeBack() === 'WRONG') return;
		if (isAgain && plan.some(x => x.mine)) {
			const first = plan.find(x => x.mine);
			if (typeof first.ops !== 'function' && (first.ops[0].kind !== 'cut' || log.find(x => x.mine).isUndone)) {
				doStep(first);
				open = [log[log.length - 1]];
				if (takeBack() === 'WRONG') return;
			}
		}
		late.get(sent);
		if (isPlaceOnly([seen(late)], seen(B))) throw PLACE;
		if (seen(late) !== seen(B)) { count.WRONG++; console.log('WRONG   for one who comes late:', title, does.join(' / ')); }
	} catch (e) {
		if (e === null) return void count['left out: issue 4065']++;
		if (e === PLACE) return void count['left out: a note without its place']++;
		count.threw++;
		if (shown++ < +show) console.log('threw', title, does.join(' / '), String(e.stack).slice(0, 4000));
	}
};
const rows = (at, n = 1, add) => ({sheet: 0, isRow: true, kind: add ? 'in' : 'out', at: at - 1, n}), cols = (at, n = 1, add) => ({...rows(at, n, add), isRow: false});
const merged = (a, b, sheet = 0) => ({id: 'm', kind: 'merged', boxes: [[a - 1, 5, b - 1, 6]]}), link = (a, b) => ({id: 'l', kind: 'link', boxes: [[a - 1, 8, b - 1, 8]]}), rule = (a, b) => ({id: 'x', kind: 'rule', boxes: [[a - 1, 2, b - 1, 2]]});
const cut = (x, toSheet) => ({sheet: 0, toSheet, kind: 'cut', box: x.boxes[0], by: [28 - x.boxes[0][0], 0]});
const I = (...ops) => ({mine: true, ops}), you = (...ops) => ({mine: false, ops});
for (const [title, items, plan, undos] of [
	['merged cells: the last row, then the last row again', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(10)), I(rows(9))], 2],
	['merged cells: a row inside, then the last row', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(5)), I(rows(9))], 2],
	['merged cells: the first row three times', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(2)), I(rows(2)), I(rows(2))], 3],
	['merged cells: the last column, then the first', [merged(2, 10)], [I(cols(7)), I(cols(6))], 2],
	['all rows of it in two steps', [merged(2, 5), link(2, 5), rule(2, 5)], [I(rows(4, 2)), I(rows(2, 2))], 2],
	['a colleague unmerges and types', [merged(2, 10)], [I(rows(10)), you({sheet: 0, kind: 'unmerge', box: [1, 5, 8, 6]}, {sheet: 0, kind: 'type', box: [3, 6], text: 'word'})], 1],
	['a colleague unmerges, a row inside', [merged(2, 10)], [I(rows(5)), you({sheet: 0, kind: 'unmerge', box: [1, 5, 8, 6]}, {sheet: 0, kind: 'type', box: [3, 6], text: 'word'})], 1],
	['a rule: the row below mine taken out', [rule(2, 4)], [I(rows(3)), you(rows(3))], 1],
	['a rule: the row above mine taken out', [rule(2, 4)], [I(rows(3)), you(rows(2))], 1],
	['a rule: its last row but one, then its last by a colleague', [rule(2, 10)], [I(rows(9)), you(rows(9))], 1],
	['a rule over two columns: the same with columns', [{id: 'x', kind: 'rule', boxes: [[1, 2, 3, 4]]}], [I(cols(4)), you(cols(4))], 1],
	['cut within the sheet', [merged(2, 10)], [I(cut(merged(2, 10), 0))], 1],
	['cut to the other sheet', [merged(2, 10)], [I(cut(merged(2, 10), 1))], 1],
	['a link cut to the other sheet, a colleague puts in rows there and here', [link(2, 5)], [I(cut(link(2, 5), 1)), you({...rows(3, 1, true), sheet: 1}), you(rows(1, 1, true))], 1],
	['the cells of a rule cut to the other sheet, a colleague deletes a row where they were', [rule(2, 6)], [I(cut(rule(2, 6), 1)), you(rows(4))], 1],
	['cut, and a colleague puts in rows above and below', [merged(2, 5), rule(2, 5)], [I(cut(merged(2, 5), 0)), you(rows(1, 1, true)), you(rows(20, 2, true))], 1],
	['cut, and a colleague unmerges it there', [merged(2, 5)], [I(cut(merged(2, 5), 0)), you({sheet: 0, kind: 'unmerge', box: [28, 5, 31, 6]}, {sheet: 0, kind: 'type', box: [29, 6], text: 'word'})], 1],
	['cut to the other sheet, and a colleague unmerges it there', [merged(2, 5)], [I(cut(merged(2, 5), 1)), you({sheet: 1, kind: 'unmerge', box: [28, 5, 31, 6]}, {sheet: 1, kind: 'type', box: [29, 6], text: 'word'})], 1],
	['cut, and a colleague merges where it was', [merged(2, 5)], [I(cut(merged(2, 5), 0)), you({sheet: 0, kind: 'merge', box: [2, 5, 3, 6]})], 1],
	['a row of it deleted, then the rest cut', [merged(2, 5)], [I(rows(3)), I(cut(merged(2, 4), 0))], 2],
	['unmerged, a colleague deletes a row of it and takes that back', [merged(2, 10)], [I({sheet: 0, kind: 'unmerge', box: [1, 5, 9, 6]}), you(rows(5)), {isBack: true}], 1],
	['unmerged, a colleague deletes its first row and takes that back', [merged(2, 10)], [I({sheet: 0, kind: 'unmerge', box: [1, 5, 9, 6]}), you(rows(2)), {isBack: true}], 1],
	['unmerged, a colleague deletes its last rows and takes that back', [merged(2, 10)], [I({sheet: 0, kind: 'unmerge', box: [1, 5, 9, 6]}), you(rows(9, 2)), {isBack: true}], 1],
	['unmerged, a colleague deletes all rows of it and takes that back', [merged(2, 10)], [I({sheet: 0, kind: 'unmerge', box: [1, 5, 9, 6]}), you(rows(2, 9)), {isBack: true}], 1],
	['unmerged, a colleague deletes a column of it and takes that back', [merged(2, 10)], [I({sheet: 0, kind: 'unmerge', box: [1, 5, 9, 6]}), you(cols(6)), {isBack: true}], 1],
	['a row of it deleted, a colleague deletes the next one and takes that back', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(5)), you(rows(7)), {isBack: true}], 1],
	['its last row deleted, a colleague deletes the one before and takes that back', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(10)), you(rows(9)), {isBack: true}], 1],
	['its column deleted, a colleague deletes a row of it and takes that back', [merged(2, 10), link(2, 10), rule(2, 10)], [I(cols(3), cols(5, 2), cols(6)), you(rows(5)), {isBack: true}], 1],
	['cut, a colleague deletes a row where it is now and takes that back', [merged(2, 5), rule(2, 5)], [I(cut(merged(2, 5), 0)), you(rows(30)), {isBack: true}], 1],
	['cut, and pasted over a part of a rule', [rule(2, 5), {id: 'y', kind: 'rule', boxes: [[28, 1, 33, 3]]}], [I(cut(rule(2, 5), 0))], 1],
	['cut, and pasted over a whole rule', [rule(2, 5), {id: 'y', kind: 'rule', boxes: [[29, 2, 30, 2]]}], [I(cut(rule(2, 5), 0))], 1],
	['cut, and pasted over a note, a link and merged cells', [rule(2, 5), {id: 'y', kind: 'note', boxes: [[29, 2, 29, 2]]}, {id: 'z', kind: 'link', boxes: [[28, 2, 29, 2]]}, {id: 'q', kind: 'merged', boxes: [[30, 2, 31, 2]]}], [I(cut(rule(2, 5), 0))], 1],
	['cut, and pasted over a part of a link', [rule(2, 5), {id: 'z', kind: 'link', boxes: [[28, 1, 29, 2]]}], [I(cut(rule(2, 5), 0))], 1],
	['cut, and pasted over one side of what a sum and a name look at, and beyond it', [rule(2, 5), {id: 'Side', kind: 'name', boxes: [[29, 1, 30, 2]]}, {id: 's9', kind: 'sum', host: 0, cell: ['r38', 'c20'], boxes: [[30, 1, 33, 2]]}], [I({...cut(rule(2, 5), 0), box: [1, 2, 4, 3]})], 1],
	['the same, and not beyond it', [rule(2, 5), {id: 'Side', kind: 'name', boxes: [[29, 1, 30, 2]]}, {id: 's9', kind: 'sum', host: 0, cell: ['r38', 'c20'], boxes: [[28, 1, 31, 2]]}], [I(cut(rule(2, 5), 0))], 1],
	['a colleague puts a row in above a note, deletes its row and takes that back', [link(2, 10)], [you(rows(2, 1, true)), you(rows(5)), {isBack: true}, I(rows(7))], 1],
	['a colleague puts a row in inside, then both of mine back', [merged(2, 10), link(2, 10), rule(2, 10)], [I(rows(10)), you(rows(5, 1, true)), I(rows(9))], 2],
]) for (const more of [[], [{id: 'n1', kind: 'note', boxes: [[4, 2, 4, 2]]}, {id: 'n2', kind: 'note', boxes: [[9, 2, 9, 2]]}, {id: 'n3', kind: 'note', boxes: [[11, 2, 11, 2]]},
	{id: 'Mine', kind: 'name', boxes: [[1, 2, 9, 2]]}, {id: 's1', kind: 'sum', host: 0, cell: ['r38', 'c20'], boxes: [[1, 2, 9, 2]]}, {id: 's2', kind: 'sum', host: 1, cell: ['r38', 'c20'], boxes: [[2, 2, 3, 2]]}]])
	round(title + (more.length ? ', with notes, sums and a name' : ''), [[...items, ...more.filter(x => (x.id !== 's2' || !title.startsWith('the cells of a rule')) && !items.some(y => x.cell && y.cell && x.host === y.host))], []], plan, undos, true);      // s2 stands where they are cut to

for (const one of String(seed).split(',')) for (let k = 0; k < +rounds; k++) {
	if (!k) q = +one * 104729 + 1;
	const items = [0, 1].map(s => {
		const res = [];
		for (let c = 1, n = 0; c < COLS - 3 && n < 3 + rnd(2); n++) {
			const kind = pick(['rule', 'rule', 'merged', 'merged', 'link']), a = 1 + rnd(8), b = a + pick([1, 1, 2, 3, 6, 9]), w = kind === 'merged' ? 1 + rnd(2) : rnd(3), boxes = [[a, c, b, c + w]];
			if (kind === 'rule' && !rnd(4)) boxes.push([b + 2, c, b + 3 + rnd(3), c + w]);
			res.push({id: 'i' + s + n, kind, boxes});
			c += w + 1 + rnd(2);
		}
		return res;
	});
	for (const s of [0, 1]) {
		const box = () => { const x = rnd(3) && pick(items[s]), a = rnd(12), c = rnd(COLS - 3); return x && isArea(x) ? x.boxes[0].slice() : [a, c, a + pick([0, 1, 3, 6]), c + rnd(2)]; };
		for (let n = 0, taken = {}; n < 3; n++) {
			const b = box(), r = pick([b[0], b[2], b[0] + 1]);
			// merged cells have one note at most, in the first of them: the editor puts them together when it merges
			if (taken[r + ' ' + b[1]] || items[s].some(x => x.kind === 'merged' && hits([r, b[1], r, b[1]], x) && (x.boxes[0][0] !== r || x.boxes[0][1] !== b[1]))) continue;
			taken[r + ' ' + b[1]] = true;
			items[s].push({id: 'n' + s + n, kind: 'note', boxes: [[r, b[1], r, b[1]]]});
		}
		items[s].push({id: 'Name' + s, kind: 'name', boxes: [box()]});
	}
	for (const host of [0, 1]) for (let n = 0; n < 3; n++) {
		const sheet = rnd(3) ? host : 1 - host, b = pick(items[sheet]).boxes[0].slice();
		items[sheet].push({id: 's' + host + n, kind: 'sum', host, cell: ['r38', 'c' + (20 + n)], boxes: [b]});
	}
	const isAlone = !rnd(4), size = w => ({rows: w.rows.length, cols: w.cols.length});
	const near = (w, isRow) => {               // often at the edge of something
		const x = rnd(4) && w.items.length && pick(pick([w.items]));
		if (!x) return rnd(isRow ? 16 : COLS - 2);
		if (!x.boxes.length) return rnd(isRow ? 16 : COLS - 2);
		const b = pick(x.boxes);
		return Math.max(0, pick(isRow ? [b[0], b[0] + 1, b[2], b[2], b[2] + 1, b[0] - 1] : [b[1], b[1] + 1, b[3], b[3] + 1]));
	};
	const act = isMine => now => {
		const sheet = rnd(5) ? 0 : 1, w = now[sheet], kind = isMine ? pick(['out', 'out', 'out', 'in', 'merge', 'unmerge', 'cut', 'cut', 'cut']) : pick(['out', 'out', 'out', 'in', 'in', 'merge', 'unmerge', 'unmerge', 'type', 'cut']);
		const isRow = rnd(3) > 0, at = near(w, isRow);
		if (size(w).rows < 14 || size(w).cols < 8) return null;
		if (kind === 'out' && isRow && at + 2 > w.rows.indexOf('r38')) return null;      // the sums stand there
		if (kind === 'out' || kind === 'in') {
			const one = {sheet, isRow, kind, at, n: 1 + rnd(2)};
			return isMine && !rnd(4) && at > 3 ? [one, {...one, at: at - 3, n: 1}] : [one];
		}
		if (kind === 'type') return [{sheet, kind, box: [near(w, true), near(w, false)], text: 'typed' + made++}];
		if (kind === 'unmerge') { const all = w.items.filter(x => x.kind === 'merged'); if (!all.length) return null; const b = pick(all).boxes[0]; return [{sheet, kind, box: b}, {sheet, kind: 'type', box: [b[2], b[3]], text: 'typed' + made++}]; }
		if (kind === 'merge') {
			const a = rnd(12), c = rnd(COLS - 4), b = [a, c, a + 1 + rnd(4), c + rnd(2)];
			return w.items.some(x => (isArea(x) && x.kind !== 'rule' || x.kind === 'note') && hits(b, x)) ? null : [{sheet, kind, box: b}];
		}
		const x = pick(w.items.filter(isArea)), b = x && x.boxes[0], isWhole = y => y.boxes.every(o => b[0] <= o[0] && o[2] <= b[2] && b[1] <= o[1] && o[3] <= b[3]);
		if (!b || x.boxes.length > 1 || w.items.some(y => y !== x && hits(b, y) && (isArea(y) || !isWhole(y)))) return null;
		// to cells below everything else, here or on the other sheet; on the other sheet nothing stands there. Not to the sheet of a sum that looks at these cells from there:
		// the editor leaves the old sheet's name in it (its own fault, before any undo)
		const toSheet = rnd(2) || w.items.some(y => y.kind === 'sum' && y.host === 1 - sheet && y.boxes.some(o => hits(b, {boxes: [o]}))) ? sheet : 1 - sheet, by = [28 - b[0], rnd(3)], end = [b[0] + by[0], b[1] + by[1], b[2] + by[0], b[3] + by[1]], there = now[toSheet];
		if (toSheet === sheet && !by[0] && !by[1]) return null;      // onto its own place: the editor does nothing, so there is no step to take back
		if (toSheet !== sheet) for (let r = end[0]; r <= end[2]; r++) for (let c = end[1]; c <= end[3]; c++) if (there.vals[there.rows[r] + ' ' + there.cols[c]] !== undefined) return null;
		// what is pasted over on the same sheet: see apply()
		return toSheet !== sheet && there.items.some(y => hits(end, y)) ? null : [{sheet, toSheet, kind: 'cut', box: b, by}];
	};
	const plan = [], mine = 1 + rnd(3);
	for (let i = 0; i < mine; i++) {
		plan.push({mine: true, ops: act(true)});
		if (!isAlone) for (let n = rnd(3); n > 0; n--) { plan.push({mine: false, ops: act(false)}); if (!rnd(3)) plan.push({isBack: true}); }
	}
	round('seed ' + one, items, plan, 1 + rnd(3), !rnd(3));
}
console.log(JSON.stringify(count), 'nothing done since: ' + alone[0] + ' taken back, ' + alone[1] + ' refused', JSON.stringify(why));
process.exit(count.WRONG + count.threw + count['no right answer'] ? 1 : 0);
