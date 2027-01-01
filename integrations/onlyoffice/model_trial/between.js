// What a colleague does to the cells, the sheets and the names of a list between a step and its undo; and sorting beside a list (P61, OFFICE-24, OFFICE-30)
// node between.js SDKJS
const T = require('./pages.js')(process.argv[2]);
const all = s => (s.dataValidations || {}).elems || [];
const show = p => p.S.sheets.map(s => all(s).map(v => v.ranges.map(r => r.getName()).sort().join() + ' ' + (v.formula1 && v.formula1.text)).sort().join('; ')).join(' | ');
const twice = p => p.S.sheets.some(s => all(s).some((a, i) => all(s).some((b, k) => k > i && a.ranges.some(x => b.ranges.some(y => x.isIntersect(y))))));
const clear = p => { const s = p.S.sheets[0]; s.dataValidations.delete(s, 'v0', true); };
const shorten = to => p => { const s = p.S.sheets[0], from = s.dataValidations.getById('v0').data, n = from.clone(); n.ranges = [p.S.at(to)]; s.dataValidations.change(s, from, n, true); };
const add = (where, text = '"b,c"') => p => {
	const {X, A} = p.S, s = p.S.sheets[0], v = new X.CDataValidation();
	v.type = A.EDataValidationType.List;
	v.ranges = [p.S.at(where)];
	v.formula1 = new (A.CDataFormula || X.CDataFormula)(text);
	s.dataValidations = s.dataValidations || new X.CDataValidations();
	s.dataValidations.add(s, v, true);
};
const rename = p => p.S.sheets[1].setName('Other');
const line = (o, sheet = 0) => p => T.line(p, {row: true, ...o}, sheet);
const sort = where => p => { const b = p.S.at(where); p.S.sheets[0].getRange3(b.r1, b.c1, b.r2, b.c2).sort(p.S.A.c_oAscSortOptions.Ascending, 0); };
let bad = 0;
for (const [name, text, mine, theirs, want] of [
	['cleared, his own list there', '$C$3:$C$8', [clear], add('F10:F14'), 'refused'],
	['cleared, his own list on two of the cells', '$C$3:$C$8', [clear], add('F13:F20'), 'refused'],
	['cleared, the same list put back by him', '$C$3:$C$8', [clear], add('F10:F14', '$C$3:$C$8'), 'refused'],
	['shortened, his own list on the rest', '$C$3:$C$8', [shorten('F10:F11')], add('F12:F14'), 'refused'],
	['rows deleted, his own list below', '$C$3:$C$8', [line({add: false, at: 12, n: 2})], add('F13:F14'), 'refused'],
	['cleared, his own list elsewhere', '$C$3:$C$8', [clear], add('H10:H14'), 'done'],
	['cleared, nothing by him', '$C$3:$C$8', [clear], null, 'done'],
	['cleared, he renames the sheet it looks at', 'Sheet2!$A$1:$A$5', [clear], rename, 'refused'],
	['cleared, he renames another sheet', '$C$3:$C$8', [clear], rename, 'done'],
	['rows in above, then the source out; his row where it stood in between', '$C$30', [line({add: true, at: 0, n: 10}), line({add: false, at: 39, n: 1})], line({add: true, at: 39, n: 1}), 'refused'],
	['the same, nothing by him', '$C$30', [line({add: true, at: 0, n: 10}), line({add: false, at: 39, n: 1})], null, 'done'],
	['cleared, he takes the name away that it uses', 'MyList', [clear], p => p.S.wb.delDefinesNames(p.S.wb.getDefinesNames('MyList').getAscCDefName()), 'refused'],
	['sorted by me, a list in the block', '$C$3:$C$8', [sort('A1:H9')], null, 'done'],
	['sorted by me, its source in the block', '$A$2:$A$6', [sort('A1:B9')], null, 'done'],
	['sorted by me, a list in the block, his row above', '$C$3:$C$8', [sort('A1:H9')], line({add: true, at: 0, n: 1}), 'any'],
	['a row in by me, sorted by him beside it', '$C$3:$C$8', [line({add: true, at: 11, n: 1})], sort('A1:H8'), 'any']]) for (const [isBack, isDenied] of theirs ? [[false, false], [true, false], [false, true]] : [[false, false], [false, true]]) {       // isBack: the colleague takes it back before my undo; isDenied: I have pressed once before, without a lock
	try {
		const [A, B] = [0, 1].map(T.make);
		for (const p of [A, B]) {
			p.S.wb.dependencyFormulas.addDefName('MyList', 'Sheet1!$C$10:$C$14', null, false);
			T.val(p.S, p.S.sheets[0], [name.startsWith('sorted') ? 'F2:F6' : 'F10:F14'], text).Id = 'v0';
			['7', '3', '5', '1', '9', '2', '8'].forEach((t, i) => p.S.sheets[0].getRange2('A' + (i + 1)).setValue(t));
			p.S.start();
		}
		const was = show(B);
		A.get(B.act(() => mine.forEach(f => f(B))));
		const mid = show(B);
		const change = theirs ? A.act(() => theirs(A)) : null;
		if (isDenied) { B.denied(); if (show(B) !== mid) throw new Error('an undo without its locks has changed the page'); }
		if (change) B.get(change);
		if (isBack) { const s = A.undo(); if (!s.length) { console.log('right |', name, '| he could not take it back'); continue; } B.get(s); }
		const before = show(B), u = B.undo();
		A.get(u);
		const got = u.length ? 'done' : 'refused';
		const ok = show(A) === show(B) && !twice(A) && !twice(B) && (want === 'any' || isBack || got === want) && (u.length ? (theirs && !isBack) || show(B) === was : show(B) === before);
		if (!ok) bad++;
		console.log(ok ? 'right' : 'WRONG', '|', name + (isBack ? ', taken back by him' : isDenied ? ', pressed once before' : ''), '|', got, '|', [was, mid, before, show(B)].join(' -> '), u.length ? '' : (B.log.slice(-1)[0] || '').slice(0, 110));
	} catch (e) {
		bad++;
		console.log('threw', name, String(e.stack).split('\n').slice(0, 5).join(' ').slice(0, 420));
	}
}
console.log(bad, 'wrong');
process.exit(bad ? 1 : 0);
