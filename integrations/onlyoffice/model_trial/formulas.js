// Filled-down formulas (one formula shared by a column) that look into other rows, several blocks of rows taken out in one step, and the undo: every cell has to
// say what it said before (P61, OFFICE-24). The same turned by a quarter: formulas filled to the right, blocks of columns. node formulas.js TREE [ROUNDS] [SEED] [SHOW] [all]: all of the fixed cases, some minutes
const [, , tree, rounds = 0, seed = 1, show = 5, all] = process.argv, T = require('./pages.js')(tree);
let state = +seed * 7919 + 1;
const rnd = n => (state = (state * 1103515245 + 12345) % 2147483648) % n, L = c => (c > 25 ? String.fromCharCode(64 + Math.floor(c / 26)) : '') + String.fromCharCode(65 + c % 26), ROWS = 26;
// everything is written for columns of formulas and blocks of rows; turned, B3 is C2
let isTurned = false;
const turn = text => !isTurned ? text : text.replace(/(\$?)\b([A-Z])(\$?)(\d+)/g, (all, x, col, y, row) => y + L(+row - 1) + x + (col.charCodeAt(0) - 64));
// as a file brings it: one formula that knows its first cell and its area
const down = (text, n) => text.replace(/([A-H]\$?)(\d+)/g, (all, col, row) => col.endsWith('$') ? all : col + (+row + n));
// cuts: a file can hold one column in several shared pieces, each with its own first cell
const fill = (p, sheet, col, from, to, text, cuts = []) => {
	const starts = [from, ...cuts.filter(r => r > from && r <= to), to + 1];
	for (let i = 0; i + 1 < starts.length; i++) piece(p, sheet, col, starts[i], starts[i + 1] - 1, down(text, starts[i] - from));
};
const piece = (p, sheet, col, from, to, text) => {
	const {X, A, sheets} = p.S, s = sheets[sheet], at = (r, c) => isTurned ? [c, r] : [r, c], first = new X.CCellWithFormula(s, ...at(from - 1, col)), f = new X.parserFormula(turn(text), first, s);
	f.parse();
	if (to > from) f.setShared(isTurned ? new A.Range(from - 1, col, to - 1, col) : new A.Range(col, from - 1, col, to - 1), first);
	for (let r = from; r <= to; r++) s._getCell(...at(r - 1, col), c => { c.setFormulaInternal(f, true); c.setValueNumberInternal(0); });
	f.buildDependencies();
};
const page = () => {
	const p = T.make(), {X, A} = p.S, wb = A.editor.wb;
	// no sheet is being added just now: the stand-in for the window says yes to everything
	const model = new Proxy(wb.model, {get: (t, k) => k === 'addingWorksheet' ? null : t[k]});
	A.editor.wb = new Proxy(wb, {get: (t, k) => k === 'model' ? model : t[k]});
	// the texts are what is asked here: nothing is calculated
	X.parserFormula.prototype.calculate = function () { return this.value = new X.cNumber(0); };
	return p;
};
const see = p => p.S.sheets.map(s => {
	const o = [];
	s.getRange3(0, 0, ...(isTurned ? [9, ROWS + 20] : [ROWS + 20, 9]))._foreachNoEmpty(c => {
		const v = c.isFormula() ? '=' + c.getFormula() : c.getValueWithoutFormat();
		if (v) o.push(L(c.nCol) + (c.nRow + 1) + v);
	});
	return o.sort().join(' ');
}).join(' || ');
const count = {right: 0, refused: 0, WRONG: 0, threw: 0}, why = {};
let shown = 0;
// columns: [sheet, column, first row, last row, text of the first cell, first rows of its further pieces]; blocks: mine, from the bottom up, true: put in; theirs: his step before my undo; isBack: he takes it back
const round = (title, columns, blocks, theirs, isBack, by) => {
	// a formula with one fixed end that is filled down does not go along with his row as it should: ONLYOFFICE's own fault (DocumentServer issue 4061), before any undo
	if (theirs && !isBack && columns.some(c => c[4].includes('$'))) return;
	try {
		const make = () => {
			const p = page();
			p.S.sheets.forEach((s, i) => { for (let r = 1; r <= ROWS; r++) s.getRange2(turn('A' + r)).setValue(String(i * 100 + r)); });
			columns.forEach(c => fill(p, ...c));
			p.S.start();
			return p;
		};
		const [A, B, late] = [make(), make(), make()], sent = [], start = see(B);
		const pass = (s, to) => { sent.push(...s); to.get(s); };
		const takeOut = p => blocks.forEach(b => {
			if (b[2]) T.line(p, {row: !isTurned, add: true, at: b[0] - 1, n: b[1]});
			else if (by === 'rows') T.line(p, {row: !isTurned, add: false, at: b[0] - 1, n: b[1]});
			else {
				const cells = p.S.sheets[0].getRange2(turn('A' + b[0]) + ':' + turn('H' + (b[0] + b[1] - 1)));
				if (isTurned) cells.deleteCellsShiftLeft();
				else cells.deleteCellsShiftUp();
			}
		});
		pass(B.act(() => takeOut(B)), A);
		if (theirs) pass(A.act(() => T.line(A, {row: !isTurned, ...theirs}, theirs.sheet || 0)), B);
		if (isBack) {
			const s = A.undo();
			if (!s.length) return;
			pass(s, B);
		}
		const before = see(B), u = B.undo();
		pass(u, A);
		late.get(sent);
		const now = see(B);
		// what it should be: his step alone
		let right = start;
		if (theirs && !isBack) {
			const C = make();
			C.act(() => T.line(C, {row: !isTurned, ...theirs, at: theirs.alone}, theirs.sheet || 0));
			right = see(C);
		}
		const isSame = see(A) === now && see(late) === now, wanted = u.length ? right : before;
		const res = !isSame || now !== wanted ? 'WRONG' : u.length ? 'right' : 'refused';
		count[res]++;
		if (!u.length) {
			const r = (B.log.slice(-1)[0] || '?').replace('undoOwnStep refused: ', '').slice(0, 60);
			why[r] = (why[r] || 0) + 1;
		}
		if (title || (res === 'WRONG' && shown++ < +show)) {
			console.log(res.padEnd(7), (isTurned ? 'turned: ' : '') + (title || JSON.stringify([columns, blocks, theirs, isBack, by])), u.length ? '' : B.log.slice(-1)[0]);
			if (res === 'WRONG') {
				const a = now.split(' '), b = wanted.split(' ');
				console.log('   is    ' + a.filter(x => !b.includes(x)).slice(0, 8).join(' ') + '\n   right ' + b.filter(x => !a.includes(x)).slice(0, 8).join(' ') + (isSame ? '' : '\n   the pages differ'));
			}
		}
	} catch (e) {
		count.threw++;
		if (shown++ < +show) console.log('threw', title, String(e.stack).slice(0, 500));
	}
};
for (isTurned of [false, true]) {
round('as found: each points to the next row, five rows out, then the first one', [[0, 1, 4, 12, 'A5*2']], [[7, 5], [4, 1]], null, false, 'rows');
for (const cut of [7, 8, 11, 12]) for (const his of [null, {add: true, at: 0, alone: 0, n: 1}])
	round('the same, two pieces, the second from row ' + cut + (his ? ', his row above' : ''), [[0, 1, 4, 12, 'A5*2', [cut]]], [[7, 5], [4, 1]], his, false, 'rows');
round('the same, his row above', [[0, 1, 4, 12, 'A5*2']], [[7, 5], [4, 1]], {add: true, at: 0, alone: 0, n: 1}, false, 'rows');
round('each adds the one above it, five rows out, then the first one', [[0, 1, 4, 12, 'B3+A4']], [[7, 5], [4, 1]], null, false, 'rows');
round('four blocks, the first note at the last one', [[0, 1, 4, 24, 'A5*2']], [[19, 2], [14, 2], [9, 2], [4, 1]], null, false, 'rows');
for (const [name, text] of [['one row up', 'B4+A5'], ['one row down', 'A6*2'], ['five rows down', 'A10*2'], ['three rows up', 'A2*2'], ['a sum down to itself', 'SUM(A3:A5)'],
	['the first cell fixed', 'SUM(A$2:A5)'], ['its own row', 'A5*2'], ['the other sheet', 'Sheet2!A6*2']])
	for (const by of all ? ['rows', 'cells'] : ['rows']) {
		for (const own of [[[0, 1, 5, 20, text, [15, 17]]], [[0, 1, 5, 20, text]]].slice(0, all ? 2 : 1)) {
			const what = name + (own[0][5] ? ' (pieces)' : '');
			round(what + ', two blocks, ' + by, own, [[14, 2], [3, 5]], null, false, by);
			round(what + ', the lower block first and far down, ' + by, own, [[12, 3], [3, 1]], null, false, by);
			round(what + ', three blocks, ' + by, own, [[22, 1], [13, 2], [3, 1]], null, false, by);
			round(what + ', his row above, taken back, ' + by, own, [[14, 2], [3, 5]], {add: true, at: 0, n: 1}, true, by);
			round(what + ', his row above, ' + by, own, [[14, 2], [3, 5]], {add: true, at: 0, alone: 0, n: 1}, false, by);
		}
	}
}
for (let k = 0; k < +rounds; k++) {
	isTurned = k % 2 === 1;
	const columns = [], blocks = [];
	for (let c = 1, n = 1 + rnd(3); c <= n; c++) {
		const from = 4 + rnd(5), to = from + 2 + rnd(ROWS - from - 4), d = [-3, -1, 1, 2, 5][rnd(5)], a = Math.max(1, from + d);
		const texts = [`A${a}*2`, `${L(c)}${from - 1}+A${from}`, `SUM(A${from - 2}:A${from + 1})`, `SUM(A$2:A${from})`, `Sheet1!A${a}*2`, `A${from}*2`, `A$${a}+A${a}`];
		columns.push([rnd(4) ? 0 : 1, c, from, to, texts[rnd(texts.length)], rnd(3) ? [from + 1 + rnd(6), from + 3 + rnd(12)].sort((x, y) => x - y) : []]);
	}
	let end = ROWS;
	for (let i = 0, n = 1 + rnd(4); i < n && end > 5; i++) {
		const size = 1 + rnd(3), at = Math.max(2, end - size - rnd(6));
		blocks.push(rnd(6) ? [at, size] : [at, size, true]);
		end = at - 1;
	}
	const kind = rnd(4), sum = blocks.reduce((s, b) => s + (b[2] ? -b[1] : b[1]), 0);
	// his row stands above all of mine, below all of mine, or on the other sheet: where it would be without mine is known then
	const theirs = [null, {add: true, at: 0, alone: 0, n: 1}, {add: true, at: ROWS + 1 - sum, alone: ROWS + 1, n: 1}, {add: !!rnd(2), at: 3, alone: 3, n: 1, sheet: 1}][kind];
	round('', columns, blocks, theirs, !!theirs && !rnd(3), rnd(4) ? 'rows' : 'cells');
}
console.log(JSON.stringify(count), JSON.stringify(why));
process.exit(count.WRONG || count.threw ? 1 : 0);
