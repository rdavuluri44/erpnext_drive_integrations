// Formulas are cut to another sheet, what they look at stays, and the cut is taken back: they look at their own sheet again, for both people, also when a
// colleague has put in a row meanwhile (P61, OFFICE-24). node cut-alone.js TREE
const T = require('./pages.js')(process.argv[2]);
const page = fill => {
	const p = T.make(), {A, wb} = p.S, view = A.editor.wb, s = p.S.sheets[0];
	// no sheet is being added just now: the stand-in for the window says yes to everything
	const model = new Proxy(wb, {get: (t, k) => k === 'addingWorksheet' ? null : t[k]});
	A.editor.wb = new Proxy(view, {get: (t, k) => k === 'model' ? model : t[k]});
	[5, 7, 11, 13].forEach((n, i) => s.getRange2('B' + (i + 2)).setValue(String(n)));
	fill(p, s);
	p.S.start();
	return p;
};
const see = p => p.S.sheets.map(s => {
	const o = [];
	s.getRange3(0, 0, 40, 12)._foreachNoEmpty(c => {
		const f = c.getFormulaParsed(), ref = f && f.getArrayFormulaRef();
		// a total over itself: the editor's number for it changes with every cut, also without an undo
		const isRound = f && (c.nRow === 5 && c.nCol === 1 && f.getFormula() === 'SUM(B2:B6)' || c.nCol === 7);
		if (f || c.getValueWithoutFormat()) o.push(s.getCell3(c.nRow, c.nCol).getName() + (f ? '=' + c.getFormula().replace(/^=/, '') : '') + (ref ? '{' + ref.getName() + '}' : '') + ' ' + (isRound ? '' : c.getValueWithoutFormat()));
	});
	return o.join('; ');
}).join(' | ');
const type = (a, v, sheet = 0) => p => p.S.sheets[sheet].getRange2(a).setValue(v), row = (at, sheet = 0) => p => T.line(p, {row: true, add: true, at, n: 1}, sheet);
const gone = (at, sheet = 0) => p => T.line(p, {row: true, add: false, at, n: 1}, sheet);
const cut = (a, b, from = 0, to = 1) => p => p.S.sheets[from]._moveRange(p.S.at(a), p.S.at(b), false, p.S.sheets[to]), both = (...all) => p => all.forEach(f => f(p));
let wrong = 0;
// want: '' the undo goes through and only the colleague's step stands; 'refused': nothing changes; 'either': one of the two
const round = (name, fill, mine, his, want = '') => {
	const [A, B, only] = [page(fill), page(fill), page(fill)], bad = [];
	if (his) only.act(() => his[1](only));
	const right = see(only);
	A.get(B.act(() => mine(B)));
	if (his) B.get(A.act(() => his[0](A)));
	const before = see(B), u = B.undo(), got = u.length ? 'taken back' : 'refused';
	A.get(u);
	if (see(A) !== see(B)) bad.push('the pages differ: ' + see(A) + ' <> ' + see(B));
	if (want !== 'either' && (want === 'refused') !== !u.length) bad.push(got + ', right is ' + (want || 'taken back') + ' ' + (B.log.slice(-1)[0] || ''));
	if (see(B) !== (u.length ? right : before)) bad.push('stands: ' + see(B) + '\n      right: ' + (u.length ? right : before));
	if (bad.length) wrong++;
	console.log(bad.length ? 'WRONG' : 'right', name + ':', bad.length ? bad.join('\n      ') : got);
};
const FORMULAS = {
	single: (p, s) => s.getRange2('B7').setValue('=B2'),
	fixed: (p, s) => s.getRange2('B7').setValue('=$B$2+B$3'),
	sum: (p, s) => s.getRange2('B7').setValue('=SUM(B2:B5)'),
	'names its sheet': (p, s) => s.getRange2('B7').setValue('=Sheet1!B2'),
	'looks also at a cell that goes along': (p, s) => { s.getRange2('B8').setValue('3'); s.getRange2('B7').setValue('=B2*B8'); },
	'looks at the sheet it goes to': (p, s) => { p.S.sheets[1].getRange2('B2').setValue('9'); s.getRange2('B7').setValue('=B2+Sheet2!B2'); },
	shared: (p, s) => {
		const {X, A} = p.S, first = new X.CCellWithFormula(s, 6, 1), f = new X.parserFormula('B2*2', first, s);
		f.parse();
		f.setShared(new A.Range(1, 6, 1, 8), first);
		for (let r = 6; r <= 8; r++) s._getCell(r, 1, c => { c.setFormulaInternal(f, true); c.setValueNumberInternal([10, 14, 22][r - 6]); });
		f.buildDependencies();
	},
	array: (p, s) => s.getRange2('B7:B9').setValue('=B2:B4*2', null, null, p.S.at('B7:B9')),
};
const same = f => [f, f];
for (const [name, fill] of Object.entries(FORMULAS)) {
	// once rows have come or gone since, the editor refuses: it cannot be certain of the texts
	const mine = cut('B7:B9', 'D20:D22'), want = name === 'array' ? 'either' : '';
	round(name, fill, mine, null, want);
	round(name + ', a row put in above', fill, mine, same(row(0)), 'either');
	round(name + ', a row put in between it and what it looks at', fill, mine, same(row(5)), 'either');
	round(name + ', a row put in inside what it looks at', fill, mine, same(row(2)), 'either');
	round(name + ', a row put in above it on the other sheet', fill, mine, same(row(0, 1)), 'either');
	round(name + ', what it looks at gets another number', fill, mine, same(type('B2', '50')), want);
	round(name + ', a word written over it there', fill, mine, same(type('D20', 'x', 1)), 'refused');
	round(name + ', a row above taken out', fill, mine, same(gone(2)), 'either');
	round(name + ', cut there and back in one step', fill, both(mine, cut('D20:D22', 'F7:F9', 1, 0)), null, 'refused');
	round(name + ', cut there and written over in the same step', fill, both(mine, type('D20', 'x', 1)), null, want);
	round(name + ', cut within the sheet', fill, cut('B7:B9', 'D20:D22', 0, 0), same(row(0)), want);
}
// two cuts in one step, as a macro can make them, one of them to the other sheet
const total = (p, s) => p.S.sheets[1].getRange2('A1').setValue('=SUM(Sheet1!B3:B5)');
round('an end of the area cut, then a cell to the other sheet', total, both(cut('B5', 'F5', 0, 0), cut('B2', 'F2')), null, 'refused');
round('a cell to the other sheet, then an end of the area cut', total, both(cut('B2', 'F2'), cut('B5', 'F5', 0, 0)), null, 'refused');
round('two cuts within the sheet', FORMULAS.sum, both(cut('B7', 'F7', 0, 0), cut('B2', 'F2', 0, 0)), null, 'either');
// a total that sums itself, cut together with the row below or above its area
const own = (p, s) => s.getRange2('B6').setValue('=SUM(B2:B6)');
round('a total over itself, with the row below', own, cut('B6:B7', 'D20:D21', 0, 0), null, 'refused');
round('a total inside its area, which stays, the end cut with the row below', (p, s) => s.getRange2('H4').setValue('=SUM(H2:H6)'), cut('H6:H7', 'D20:D21', 0, 0), null, 'refused');
round('a total under its area, with the last row of it', (p, s) => s.getRange2('B6').setValue('=SUM(B2:B5)'), cut('B5:B6', 'D20:D21', 0, 0), null);
round('running totals, cut with what they add', (p, s) => { s.getRange2('D3').setValue('=SUM(B2:B3)'); s.getRange2('D4').setValue('=SUM(B2:B4)'); }, cut('B3:D4', 'F20:H21', 0, 0), null);
round('a total over itself, alone', own, cut('B6', 'D20', 0, 0), null);
round('a total beside, with the row below', (p, s) => s.getRange2('D1').setValue('=SUM(B2:B5)'), cut('B5:B6', 'D20:D21', 0, 0), null);
round('a total under its area, with the row below', (p, s) => s.getRange2('B6').setValue('=SUM(B2:B5)'), cut('B6:B7', 'D20:D21', 0, 0), null);
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
