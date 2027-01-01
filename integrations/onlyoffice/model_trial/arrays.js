// Array formulas, formulas that a step writes itself, and the total of a table: several blocks taken out in one step, and the undo (P61, OFFICE-24).
// node arrays.js TREE
const T = require('./pages.js')(process.argv[2]);
const name = c => { let s = ''; for (c++; c; c = (c - 1) / 26 | 0) s = String.fromCharCode(65 + (c - 1) % 26) + s; return s; };
// the area of an array formula is compared too: the text can be right while it is not
const see = p => p.S.sheets.map(s => {
	const o = [];
	s.getRange3(0, 0, 60, 30)._foreachNoEmpty(c => {
		const f = c.isFormula() && c.getFormulaParsed(), a = f && f.getArrayFormulaRef();
		const v = f ? '=' + c.getFormula() + (a ? '{' + a.getName() + '}' : '') : c.getValueWithoutFormat();
		if (v) o.push(name(c.nCol) + (c.nRow + 1) + v);
	});
	return o.sort().join(' ');
}).join(' || ');
const shared = (p, box, text, isArray) => {
	const {X, A} = p.S, s = p.S.sheets[0], b = s.getRange2(box).bbox, w = new X.CCellWithFormula(s, b.r1, b.c1), f = new X.parserFormula(text, w, s);
	f.parse();
	if (isArray) f.setArrayFormulaRef(b.clone()); else f.setShared(new A.Range(b.c1, b.r1, b.c2, b.r2), w);
	for (let r = b.r1; r <= b.r2; r++) for (let c = b.c1; c <= b.c2; c++) s._getCell(r, c, x => { x.setFormulaInternal(f, true); x.setValueNumberInternal(0); });
	f.buildDependencies();
};
const array = (box, text) => p => shared(p, box, text, true), one = (cell, text) => p => p.S.sheets[0].getRange2(cell).setValue('=' + text), none = () => {};
const type = (box, text) => p => { const r = p.S.sheets[0].getRange2(box); r.setValue('=' + text, null, null, r.bbox); };
const row = (at, n, add) => p => T.line(p, {row: true, add: !!add, at: at - 1, n}), col = (at, n) => p => T.line(p, {row: false, add: false, at: at - 1, n});
const total = p => {
	const {A, X, wb, sheets: [s]} = p.S;
	s.autoFilters.handlers = s.handlers = wb.handlers = {trigger: () => {}};
	['No', '1', '2', '3'].forEach((v, i) => s.getRange2('F' + (6 + i)).setValue(v));
	s.autoFilters.addAutoFilter('TableStyleLight9', new A.Range(5, 5, 5, 8));
	const t = s.TableParts[0], c = t.TableColumns[0];
	t.TotalsRowCount = 1;
	t.changeRef(null, 1);
	c.TotalsRowFunction = A.ETotalsRowFunction ? A.ETotalsRowFunction.totalrowfunctionCustom : 3;
	const f = new X.parserFormula('A20+A30', c, s);
	f.parse();
	f.buildDependencies();
	c.TotalsRowFormula = f;
	s.getRange2('F10').setValue('=A20+A30');
};
let wrong = 0;
// isFree: a refusal is as good as the right undo, but nothing between them
const round = (title, setup, steps, isFree, his) => {
	try {
		const make = () => {
			const p = T.make(), {X, A} = p.S, wb = A.editor.wb, s = p.S.sheets[0], model = new Proxy(wb.model, {get: (t, k) => k === 'addingWorksheet' ? null : t[k]});
			A.editor.wb = new Proxy(wb, {get: (t, k) => k === 'model' ? model : t[k]});
			X.parserFormula.prototype.calculate = function () { return this.value = new X.cNumber(0); };
			for (let r = 1; r <= 40; r++) s.getRange2('A' + r).setValue(String(r));
			for (let c = 1; c < 24; c++) s.getRange2(name(c) + '1').setValue(String(c));
			setup(p);
			p.S.start();
			return p;
		};
		const [A, B] = [make(), make()];
		let right = see(B);
		A.get(B.act(() => steps.forEach(f => f(B))));
		if (his) {
			B.get(A.act(() => his(A)));
			const C = make();
			C.act(() => his(C));
			right = see(C);
		}
		const before = see(B), u = B.undo();
		A.get(u);
		const now = see(B), isRight = see(A) === now && (u.length ? now === right : !!isFree && now === before);
		if (!isRight) wrong++;
		console.log(isRight ? 'right' : 'WRONG', title + (u.length ? '' : ', refused: ' + (B.log.slice(-1)[0] || '').replace('undoOwnStep refused: ', '')));
		if (!isRight) {
			const a = now.split(' '), b = right.split(' ');
			console.log('   is    ' + a.filter(x => !b.includes(x)).slice(0, 8).join(' ') + '\n   right ' + b.filter(x => !a.includes(x)).slice(0, 8).join(' ') + (see(A) === now ? '' : '\n   the pages differ'));
		}
	} catch (e) {
		wrong++;
		console.log('threw', title, String(e.stack).slice(0, 400));
	}
};
const far = [row(15, 2), row(3, 1)], above = row(1, 1, true);
round('array, each reads a row that goes', array('C20:C22', 'A3*2'), far);
round('the same, his row above', array('C20:C22', 'A3*2'), far, true, above);
round('array, the sum over both blocks', array('C20:C22', 'SUM(A3:A14)'), far);
round('array of two by two', array('C20:D21', 'A3:B4*2'), [row(10, 2), row(3, 1)]);
round('array beside each other, columns', array('J3:L3', 'SUM(C1:E1)'), [col(7, 2), col(3, 1)]);
round('array, reads below', array('C20:C22', 'SUM(A25:A28)'), far);
round('array of one cell', array('C20:C20', 'SUM(A3:A14)'), far);
round('array, one block', array('C20:C22', 'A3*2'), [row(3, 1)]);
round('array, blocks at both ends of the sum, below it', array('C3:C5', 'SUM(A10:A30)'), [row(30, 1), row(10, 1)]);
round('array, blocks at both ends of the sum, around it', array('C20:C22', 'SUM(A3:A30)'), [row(30, 1), row(3, 1)]);
round('array, blocks at both ends of the sum, above it', array('C20:C22', 'SUM(A3:A16)'), [row(16, 2), row(3, 1)]);
round('a block through the array itself', array('C20:C22', 'A3*2'), [row(21, 1), row(3, 1)], true);
const write = one('C20', 'A19*2');
for (const [what, setup] of [['empty before', none], ['a formula before', one('C20', 'A30*3')], ['one of a filled-down column before', p => shared(p, 'C20:C25', 'A21*3')]]) {
	round('written, then hit, ' + what, setup, [write, row(19, 1)]);
	round('written, then two blocks, ' + what, setup, [write, row(15, 2), row(17, 1)]);
}
round('hit, written, hit again', one('C20', 'A3*2'), [row(3, 1), one('C19', 'A5*2'), row(5, 1)]);
round('its own row read is gone, written, hit again', one('C20', 'A30*3'), [row(30, 1), write, row(19, 1)]);
round('moved, written, hit', one('C20', 'A30*3'), [row(5, 1), one('C19', 'A18*2'), row(18, 1)]);
round('an array written, then hit', one('C20', 'A30*3'), [type('C20:C21', 'A19*2'), row(19, 1)], true);
// refused: the change that takes an array formula away is not known to the undo
round('all of an array goes', array('C20:D22', 'A3*2'), [row(20, 3)], true);
round('all of it goes, and a row that it reads', array('C20:D22', 'A3*2'), [row(19, 6), row(3, 1)], true);
// the total formula that the table itself keeps stays #REF! after an undo, in the untouched editor and with one person alone too: only its cell is looked at
round('the total of a table, its cell goes', total, [row(30, 1)]);
round('the total of a table, two blocks', total, [row(30, 1), row(20, 1)]);
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
