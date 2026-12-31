// One puts in or deletes whole rows or columns and takes that back after a colleague has moved cells; also when the first try got no lock (P61). node pressed-again.js TREE
const T = require('./pages.js')(process.argv[2]);
const see = p => { const s = p.S.sheets[0], o = []; for (let r = 1; r <= 13; r++) o.push('ABCDEF'.split('').map(c => s.getRange2(c + r).getValue()).join('.')); return o.join(' / '); };
const down = box => p => p.S.sheets[0].getRange2(box).addCellsShiftBottom(), up = box => p => p.S.sheets[0].getRange2(box).deleteCellsShiftUp();
const right = box => p => p.S.sheets[0].getRange2(box).addCellsShiftRight(), rows = (at, n, add) => p => T.line(p, {row: true, add, at, n});
const page = () => { const p = T.make(); for (let r = 1; r <= 9; r++) 'ABCDEF'.split('').forEach(c => p.S.sheets[0].getRange2(c + r).setValue(c + r)); p.S.start(); return p; };
let wrong = 0;
// `alone`: his step in a file without mine, where the same cells stand at another place
for (const [name, mine, theirs, isBack, alone] of [
	['rows 6:7 in, his cells A3:C3 down', rows(5, 2, true), down('A3:C3'), false],
	['rows 6:7 in, his cells A3:C3 out', rows(5, 2, true), up('A3:C3'), false],
	['rows 6:7 in, his cells A9:C9 down', rows(5, 2, true), down('A9:C9'), true, down('A7:C7')],
	['rows 6:7 in, his whole row 3 in', rows(5, 2, true), rows(2, 1, true), true],
	['rows 6:7 out, his cells A3:C3 down', rows(5, 2, false), down('A3:C3'), false],
	['rows 6:7 out, his cells A3:C3 out', rows(5, 2, false), up('A3:C3'), false],
	['rows 6:7 out, his whole row 3 in', rows(5, 2, false), rows(2, 1, true), true],
	['rows 6:7 out, his whole row 3 out', rows(5, 2, false), rows(2, 1, false), true],
	['columns B:C in, his cell A4 right', p => T.line(p, {row: false, add: true, at: 1, n: 2}), right('A4'), false]])
	for (const isPressedBefore of [false, true]) {
		const [A, B, C] = [page(), page(), page()], bad = [];
		C.act(() => (alone || theirs)(C));								// only his step: that is what stands when mine is taken back
		const only = see(C);
		A.get(B.act(() => mine(B)));
		const change = A.act(() => theirs(A));
		if (isPressedBefore) {
			const co = B.S.C.CollaborativeEditing, ask = co.askUndoLocks, before = see(B);
			let asked = 0;
			co.askUndoLocks = (locks, callback) => { asked++; callback(false); };
			if (B.undo().length || see(B) !== before) bad.push('the first try changed something');
			// given up for good before that, the second press would have nothing to take back, and look the same as refused
			if (asked !== 1) bad.push('the first try asked for its locks ' + asked + ' times');
			if (!B.S.C.CollaborativeEditing.CoHistory.OwnRanges.length) bad.push('the first try gave the step up');
			co.askUndoLocks = ask;
		}
		B.get(change);
		const before = see(B), u = B.undo();
		A.get(u);
		if (!!u.length !== isBack) bad.push(u.length ? 'taken back' : 'refused');
		if (see(A) !== see(B)) bad.push('the pages differ');
		if (see(B) !== (u.length ? only : before)) bad.push('not as it should stand: ' + see(B));
		if (bad.length) wrong++;
		console.log(bad.length ? 'WRONG' : 'right', name + (isPressedBefore ? ', tried once before' : '') + ':', bad.length ? bad.join('; ') : isBack ? 'taken back' : 'refused, nothing changed');
	}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
