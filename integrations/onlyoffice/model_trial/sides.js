// The cells of a coloured rule after cells beside or in it were deleted or put in sideways or upward, and the undo of it: the same cells as before, in one piece or in several (P61). node sides.js TREE
const T = require('./pages.js')(process.argv[2]);
const cells = list => { const o = new Set(); list.forEach(x => { for (let r = x.r1; r <= x.r2; r++) for (let c = x.c1; c <= x.c2; c++) o.add(String.fromCharCode(65 + c) + (r + 1)); }); return [...o].sort().join(); };
let wrong = 0;
const see = p => Object.values(p.S.sheets[0].aConditionalFormattingRules || {}).map(r => cells(r.ranges) + ' ' + r.aRuleElements[0].Text).join(' ; ');
for (const [what, box, way] of [['C5 to the left', 'C5:C5', 'left'], ['B5 to the left', 'B5:B5', 'left'], ['C5:D5 to the left', 'C5:D5', 'left'], ['C2 to the left', 'C2:C2', 'left'], ['C5 up', 'C5:C5', 'up'], ['C5 to the right (put in)', 'C5:C5', 'right'], ['A5:A6 to the left', 'A5:A6', 'left']]) {
	const [A, B] = [T.make(), T.make()];
	for (const p of [A, B]) {
		const {X, A: a, sheets: [s]} = p.S, v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF();
		v.ranges = [p.S.at('C2:C9')]; f.Text = '$C2>50'; v.type = a.ECfType.expression; v.aRuleElements.push(f); v.id = 'r'; s.addCFRule(v);
		for (let r = 1; r <= 9; r++) 'ABCDE'.split('').forEach(c => s.getRange2(c + r).setValue(c + r));
		p.S.start();
	}
	const b = see(B);
	A.get(B.act(() => { const s = B.S.sheets[0], R = B.S.at(box); if (way === 'left') s._shiftCellsLeft(R); if (way === 'up') s._shiftCellsUp(R); if (way === 'right') s._shiftCellsRight(R); }));
	const step = see(B);
	const u = B.undo();
	A.get(u);
	if (u.length ? see(B) !== b || see(A) !== b : see(B) !== step || see(A) !== step) wrong++;
	console.log((see(B) === b && see(A) === b ? 'right  ' : u.length ? 'WRONG  ' : 'refused') + ' ' + what, '| step', step, '| B', see(B), '| A', see(A));
}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
