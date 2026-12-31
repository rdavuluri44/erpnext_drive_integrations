// Cells cut to another sheet, and the cut taken back: sums and names over them are as before, or it is refused. Refused only where the block covers the whole width
// of such an area and reaches beyond one end of it (P61). node cutback.js TREE
const T = require('./pages.js')(process.argv[2]);
const see = p => ['J1', 'J2', 'J3', 'J4'].map(c => p.S.sheets[0].getRange2(c).getFormula()).join(' ') + ' | name ' + p.S.wb.dependencyFormulas.getDefNameByName('N', null).ref;
let wrong = 0;
for (const [name, box, dr, dc, to] of [['B26:B26', 'B26:B26', 0, 6, 1], ['B22:B26', 'B22:B26', 0, 6, 1], ['B22:B27', 'B22:B27', 0, 6, 1], ['B22:C26', 'B22:C26', 0, 6, 1], ['A22:B26', 'A22:B26', 0, 6, 1], ['A22:C26', 'A22:C26', 0, 6, 1], ['A22:C27', 'A22:C27', 0, 6, 1], ['B20:B22', 'B20:B22', 0, 6, 1], ['B19:B22', 'B19:B22', 0, 6, 1], ['B18:C22', 'B18:C22', 0, 6, 1], ['C19:C27', 'C19:C27', 0, 6, 1], ['C20:C26', 'C20:C26', 0, 6, 1], ['C20:D26', 'C20:D26', 0, 6, 1], ['B19:B27', 'B19:B27', 0, 6, 1], ['A20:B26', 'A20:B26', 0, 6, 1], ['B20:B26', 'B20:B26', 0, 6, 1]]) {
	const [A, B] = [T.make(), T.make()];
	for (const p of [A, B]) {
		const s = p.S.sheets[0];
		for (let r = 15; r <= 30; r++) ['B', 'C'].forEach(c => s.getRange2(c + r).setValue(String(r)));
		['=SUM($B$20:$B$26)', '=SUM(B20:B26)', '=SUM(B20:C26)', '=SUM(B1:B40)'].forEach((f, i) => s.getRange2('J' + (i + 1)).setValue(f));
		p.S.wb.dependencyFormulas.addDefName('N', 'Sheet1!$B$20:$B$26', null, false);
		p.S.start();
	}
	const before = see(B), s = B.S.sheets[0], from = B.S.at(box);
	A.get(B.act(() => s._moveRange(from, new B.S.A.Range(from.c1 + dc, from.r1 + dr, from.c2 + dc, from.r2 + dr), false, B.S.sheets[to])));
	const step = see(B), u = B.undo();
	A.get(u);
	const must = ['B22:B27', 'A22:C27', 'B19:B22', 'B18:C22', 'C20:D26', 'A20:B26'].includes(name) ? 'refused' : 'right', is = !u.length ? 'refused' : see(B) === before && see(A) === before ? 'right' : 'WRONG';
	if (is !== must) wrong++;
	console.log(name.padEnd(9) + (!u.length ? 'refused' : see(B) === before && see(A) === before ? 'right  ' : 'WRONG  ') + ' ' + see(B) + (see(A) === see(B) ? '' : '\n     A    ' + see(A)) + (B.log.length ? '\n     ' + B.log.join().slice(0, 140) : ''));
}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
