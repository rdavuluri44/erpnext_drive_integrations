// What an undo asks for while a colleague holds a lock, and whether that lock is in its way (P61). node locks.js TREE
const T = require('./pages.js')(process.argv[2]);
let wrong = 0;
const say = (name, got, right) => { if (got !== right) wrong++; console.log(got === right ? 'right' : 'WRONG', name + ':', got, got === right ? '' : ', right is ' + right); };
// the colleague's lock: cells he types in, rows he puts in, or the sheet
const theirs = (p, kind, c1, r1, c2, r2) => {
	const {X, C, sheets} = p.S, co = C.CollaborativeEditing, E = X.c_oAscLockTypeElem, sub = X.c_oAscLockTypeElemSubType, id = sheets[0].getId();
	const lock = new X.CLock(kind === 'sheet' ? co.getLockInfo(E.Sheet, null, id, id) : co.getLockInfo(E.Range, kind === 'rows' ? sub.InsertRows : null, id, new X.asc_CCollaborativeRange(c1, r1, c2, r2)));
	lock.setType(C.c_oAscLockTypes.kLockTypeOther, false);
	return lock;
};
const undo = (name, does, lock, right) => {
	const p = T.make(), {S} = p, {C, X} = S, s = S.sheets[0], co = C.CollaborativeEditing;
	for (let r = 1; r <= 9; r++) ['A', 'B', 'C'].forEach(c => s.getRange2(c + r).setValue(c + r));
	s._getRow(6, row => row.setHeight(30));
	S.start();
	co.m_nUseType = -1;					// others are in the file
	p.act(() => does(p));
	const get = X.getUndoLocks;
	let locks = null, isFree = null;
	X.getUndoLocks = (reverse, note) => {
		locks = get(reverse, note);
		if (locks) {
			co.m_arrNeedUnlock = lock ? [theirs(p, ...lock)] : [];
			isFree = !co.isLockedByOthers(locks.map(l => co.getLockInfo(l.type, l.subType, l.sheet, l.info)));
			co.m_arrNeedUnlock = [];
		}
		return locks;
	};
	p.undo();
	X.getUndoLocks = get;
	say(name, !locks ? 'no lock is known' : isFree ? 'goes on' : 'in the way', right);
	return locks;
};
const rows = (add, at, n) => p => T.line(p, {row: true, add, at, n});
const FAR = ['cells', 4, 24, 4, 24];		// E25
undo('rows put in, a word far below', rows(true, 5, 2), FAR, 'goes on');
undo('deleted rows, one with a height of its own, a word far below', rows(false, 5, 2), FAR, 'goes on');
undo('the same, a word above', rows(false, 5, 2), ['cells', 0, 1, 0, 1], 'goes on');
undo('rows put in, a word in one of them', rows(true, 5, 2), ['cells', 0, 5, 0, 5], 'in the way');
undo('deleted rows, the colleague puts in rows', rows(false, 5, 2), ['rows', 0, 20, 16383, 21], 'in the way');
undo('deleted rows, the colleague has the sheet', rows(false, 5, 2), ['sheet'], 'in the way');
undo('a word, the colleague types in the same cell', p => p.S.sheets[0].getRange2('B3').setValue('new'), ['cells', 1, 2, 1, 2], 'in the way');
undo('a word, the colleague types beside it', p => p.S.sheets[0].getRange2('B3').setValue('new'), ['cells', 2, 2, 2, 2], 'goes on');
const chart = (p, id = 'chart1') => {
	const it = p.S.w.AscFormat.builder_CreateChart(3000000, 2000000, 'bar', [], ['a'], [[1, 2, 3]], 2, null);
	it.Id = id;						// without a server nobody gives it one
	it.setBDeleted(false);
	it.setWorksheet(p.S.sheets[0]);
};
const locks = undo('a chart, a word elsewhere', chart, FAR, 'goes on');
say('a chart asks for itself alone', JSON.stringify((locks || []).map(l => l.info)), '["chart1"]');
undo('the print settings of a chart alone, without the chart', p => { new p.S.w.AscFormat.CPrintSettings().setHeaderFooter(new p.S.w.AscFormat.CHeaderFooterChart()); }, null, 'no lock is known');
const print = p => { new p.S.w.AscFormat.CPrintSettings().setHeaderFooter(new p.S.w.AscFormat.CHeaderFooterChart()); };
undo('a chart with its print settings', p => { chart(p); print(p); }, FAR, 'goes on');
undo('two charts and print settings that may belong to either', p => { chart(p, 'chart1'); chart(p, 'chart2'); print(p); }, FAR, 'no lock is known');
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
