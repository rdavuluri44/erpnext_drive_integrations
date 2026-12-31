// Many blocks of whole rows or columns in one undo: how many locks it asks for, and that they cover all that it writes (P61, OFFICE-24). node frames.js TREE
const T = require('./pages.js')(process.argv[2]);
let wrong = 0;
const say = (name, got, right) => { if (got !== right) wrong++; console.log(got === right ? 'right' : 'WRONG', name + ':', got, got === right ? '' : ', right is ' + right); };
const L = c => String.fromCharCode(65 + c);
// n blocks: every second row or column goes out, or a new one comes in before it
const trial = (n, isRow, isAdd, lock, right, table) => {
	const p = T.make(), {X, A, C, sheets: [s], wb} = p.S, co = C.CollaborativeEditing, name = n + ' blocks of ' + (isRow ? 'rows' : 'columns') + (isAdd ? ' put in' : ' taken out') + (table ? ' of a ' + table : '');
	const at = (line, cross) => isRow ? s.getCell3(line, cross) : s.getCell3(cross, line);
	for (let i = 0; i < Math.min(2 * n + 4, 400); i++) at(i, 0).setValue(String(i + 1));
	// far away: a sum that loses its last cell, and a name that loses all of its cells
	const last = 2 * (n - 1) + 3, spot = (line, abs) => isRow ? (abs ? '$A$' : 'A') + (line + 1) : (abs ? '$' : '') + s.getCell3(0, line).getName().replace(/\d/g, '') + (abs ? '$1' : '1');
	const far = 2 * n + 50;
	if (!isAdd) {
		at(far, 3).setValue('=SUM(' + spot(last - 1) + ':' + spot(last) + ')');
		wb.dependencyFormulas.addDefName('Mine', 'Sheet1!' + spot(last, true), null, false);
	}
	if (table) {
		s.autoFilters.handlers = s.handlers = wb.handlers = {trigger: () => {}};
		s.getRange2('A3').setValue('No');
		s.autoFilters.addAutoFilter(table === 'table' ? 'TableStyleLight9' : null, new A.Range(0, 2, 0, 2 * n + 10));
	}
	p.S.start();
	co.m_nUseType = -1;					// others are in the file, and they give every lock
	co.askUndoLocks = (all, done) => done(true);
	p.act(() => { for (let i = n - 1; i >= 0; i--) T.line(p, {row: isRow, add: isAdd, at: 2 * i + 3, n: 1}); });
	const get = X.getUndoLocks, sub = X.c_oAscLockTypeElemSubType, E = X.c_oAscLockTypeElem, id = s.getId();
	let locks = null, isFree = null;
	X.getUndoLocks = (reverse, note) => {
		locks = get(reverse, note);
		if (locks && lock !== undefined) {
			const own = new X.CLock(co.getLockInfo(E.Range, null, id, new X.asc_CCollaborativeRange(isRow ? 0 : lock, isRow ? lock : 0, isRow ? 0 : lock, isRow ? lock : 0)));
			own.setType(C.c_oAscLockTypes.kLockTypeOther, false);
			co.m_arrNeedUnlock = [own];
			isFree = !co.isLockedByOthers(locks.map(l => co.getLockInfo(l.type, l.subType, l.sheet, l.info)));
			co.m_arrNeedUnlock = [];
		}
		return locks;
	};
	const u = p.undo();
	X.getUndoLocks = get;
	if (!locks) return say(name, 'no locks: ' + p.log.slice(-1)[0], '');
	if (lock !== undefined) return say(name + ', a word of a colleague in line ' + (lock + 1), isFree ? 'goes on' : 'in the way', right);
	const kind = sub[(isAdd ? 'Delete' : 'Insert') + (isRow ? 'Rows' : 'Columns')], lines = locks.filter(l => l.subType === kind), each = isAdd ? 1 : 2;
	say(name + ', locks', locks.length < 60 && lines.length === (n > 25 ? 1 : n), true);
	// where each block stands in the sheet as it is before the undo
	const holds = (a, r, c) => l => l.type === E.Range && a.includes(l.subType) && l.sheet === id && l.info.r1 <= r && r <= l.info.r2 && l.info.c1 <= c && c <= l.info.c2;
	let open = 0;
	for (let i = 0; i < n; i++) {
		const line = isAdd ? 3 * i + 3 : i + 3;		// what this undo takes out, or where it puts in
		for (const cross of [0, 9]) for (const k of isAdd ? [[kind]] : [[kind], [null]]) if (!locks.some(holds(k, isRow ? line : cross, isRow ? cross : line))) open++;
	}
	say(name + ', places without a lock', open, 0);
	if (!isAdd) {
		say(name + ', the sum far away has its own', locks.some(holds([null], isRow ? far - n : 3, isRow ? 3 : far - n)), true);
		say(name + ', the name has its own', locks.some(l => l.type === E.Object && l.sheet === -1), true);
	}
	console.log('      ', locks.length, 'locks,', u.length, 'changes sent');
};
for (const n of [25, 26]) for (const isRow of [true, false]) for (const isAdd of [false, true]) trial(n, isRow, isAdd);
for (const n of [1000, 2499]) for (const isAdd of [false, true]) trial(n, true, isAdd);
// a thousand columns taken out are refused before any lock is asked for: too long
for (const isAdd of [false, true]) trial(400, false, isAdd);
for (const table of ['table', 'filter']) for (const n of [25, 26, 1000]) trial(n, true, false, undefined, undefined, table);
// what was taken out stands between lines 4 and n + 3 now: line 5 is between two places
for (const isRow of [true, false]) {
	trial(25, isRow, false, 1, 'goes on');
	trial(26, isRow, false, 1, 'goes on');
	trial(26, isRow, false, 60, 'goes on');
	trial(26, isRow, false, 15, 'in the way');
	trial(25, isRow, true, 7, 'goes on');
	trial(26, isRow, true, 7, 'in the way');
	trial(26, isRow, true, 1, 'goes on');
}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
