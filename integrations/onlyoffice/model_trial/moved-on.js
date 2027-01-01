// One cuts cells to another place, a colleague cuts them from there or pastes over them, and the first one presses Undo: the colleague's step must not go
// without a word (P61, OFFICE-24). node moved-on.js TREE
const T = require('./pages.js')(process.argv[2]);
const see = p => p.S.sheets.map(s => {
	const o = [];
	s.getRange3(0, 0, 30, 12)._foreachNoEmpty(c => { const v = c.getValueWithoutFormat(); if (v) o.push(s.getCell3(c.nRow, c.nCol).getName() + '=' + v); });
	return o.join(' ') + s.mergeManager.getAll().map(m => ' merged ' + m.bbox.getName()).join('');
}).join(' | ');
const box = (p, a) => p.S.sheets[0].getRange2(a).getBBox0();
const cut = (a, b, from = 0, to = from) => p => p.S.sheets[from]._moveRange(box(p, a), box(p, b), false, p.S.sheets[to]);
const lines = (row, add, at, n) => p => T.line(p, {row, add, at, n}), type = (a, v) => p => p.S.sheets[0].getRange2(a).setValue(v), both = (...all) => p => all.forEach(f => f(p));
const page = isMerged => {
	const p = T.make(), s = p.S.sheets[0];
	s.getRange2('A20').setValue('other');
	['B2', 'C2', 'B3', 'C3'].forEach((c, i) => { if (!isMerged || !i) s.getRange2(c).setValue('w' + i); });
	if (isMerged) s.getRange2('B2:C3').merge(0);
	p.S.start();
	return p;
};
let wrong = 0;
// mine: my steps, his: what the colleague does after them (more than one: each a step of its own; 'undo': he takes his last one back), isMine: refused, but not because of him, right: how many of my steps go back, and what stands then (without the last one: as before)
const round = (name, mine, his, right, after, isMerged, isMine) => {
	const [A, B] = [page(isMerged), page(isMerged)], bad = [];
	mine.forEach(does => A.get(B.act(() => does(B))));
	[].concat(his || []).forEach(does => B.get('undo' === does ? A.undo() : A.act(() => does(A))));
	let said = [], back = 0;
	const co = B.S.C.CollaborativeEditing;
	// what the notice is made of: true is "Someone changed it since."
	let mark = null;
	Object.defineProperty(co, 'RefusedUndo', {configurable: true, get: () => mark, set: v => { mark = v; if (v) said.push(v.isForeign); }});
	for (let i = 0; i < mine.length; i++) {
		const before = see(B), u = B.undo();
		A.get(u);
		if (u.length) back++;
		else if (see(B) !== before) bad.push('refused, and something changed');
	}
	if (see(A) !== see(B)) bad.push('the pages differ');
	if (back !== right) bad.push(back + ' of ' + mine.length + ' taken back, right is ' + right);
	if (after && see(B) !== after) bad.push('stands: ' + see(B));
	if (right < mine.length && !(said.length && said.every(x => x === !isMine))) bad.push('the notice does not name a colleague: ' + JSON.stringify(said));
	if (bad.length) wrong++;
	console.log(bad.length ? 'WRONG' : 'right', name + (isMerged ? ' (merged)' : '') + ':', bad.length ? bad.join('; ') : right === mine.length ? 'taken back' : 'refused');
};
const there = cut('B2:C3', 'E10:F11'), away = cut('B2:C3', 'E10:F11', 0, 1);
for (const isMerged of [false, true]) {
	const say = (name, mine, his, right, after) => round(name, mine, his, right, after, isMerged);
	say('moved on', [there], cut('E10:F11', 'H20:I21'), 0);
	say('moved on with cells around them', [there], cut('D9:G12', 'H20:K23'), 0);
	say('moved back to where they came from', [there], cut('E10:F11', 'B2:C3'), 0);
	say('moved on to another sheet', [there], cut('E10:F11', 'H20:I21', 0, 1), 0);
	say('a row in above, then moved on', [there], both(lines(true, true, 0, 1), cut('E11:F12', 'H20:I21')), 0);
	say('I to another sheet, moved on there', [away], cut('E10:F11', 'H20:I21', 1), 0);
	say('I to another sheet, moved back to the first', [away], cut('E10:F11', 'H20:I21', 1, 0), 0);
	say('other cells cut over them', [there], cut('A20:B21', 'E10:F11'), 0);
	say('I moved them twice, then he', [there, cut('E10:F11', 'E14:F15')], cut('E14:F15', 'H20:I21'), 0);
	const first = see(page(isMerged));
	say('nobody else', [there], null, 1, first);
	const on = cut('E10:F11', 'H20:I21'), back = cut('H20:I21', 'E10:F11');
	say('moved on and back again', [there], both(on, back), 1, first);
	say('moved on, and he takes it back', [there], [on, 'undo'], 1, first);
	say('moved on with cells around them, and he takes it back', [there], [cut('D9:G12', 'H20:K23'), 'undo'], 1, first);
	say('moved on to another sheet, and he takes it back', [there], [cut('E10:F11', 'H20:I21', 0, 1), 'undo'], 1, first);
	say('I to another sheet, moved on there, and he takes it back', [away], [cut('E10:F11', 'H20:I21', 1), 'undo'], 1, first);
	say('moved on, he takes it back, then moved on again', [there], [on, 'undo', on], 0);
	say('moved on twice, and he takes one back', [there], [on, cut('H20:I21', 'H24:I25'), 'undo'], 0);
	say('moved on twice, and he takes both back', [there], [on, cut('H20:I21', 'H24:I25'), 'undo', 'undo'], 1, first);
	say('moved on, a row in above, then cut back', [there], [on, lines(true, true, 0, 1), cut('H21:I22', 'E11:F12')], 1);
	say('moved on, then cut back one row too low', [there], [on, cut('H20:I21', 'E11:F12')], 0);
	say('moved on, a word in it, then cut back', [there], [on, type('H20', 'x'), back], 1);
	const copy = p => p.S.sheets[0]._moveRange(box(p, 'B2:C3'), box(p, 'E10:F11'), true, p.S.sheets[0]);
	if (!isMerged) {
		say('I copied them, he cuts the copy on', [copy], on, 0);
		say('I copied them, he cuts the copy to another sheet', [copy], cut('E10:F11', 'H20:I21', 0, 1), 0);
		say('I copied them, he cuts the copy on and takes it back', [copy], [on, 'undo'], 1, first);
		say('I copied them, he cuts what I copied from', [copy], cut('B2:C3', 'H20:I21'), 1);
		say('I copied them, a row in above', [copy], lines(true, true, 0, 1), 1);
	} else {
		round('I copied merged cells', [copy], null, 0, '', true, true);		// the merge comes along without a record of its own
	}
	say('I moved them twice', [there, cut('E10:F11', 'E14:F15')], null, 2, first);
	say('a row in above', [there], lines(true, true, 0, 1), 1);
	say('a column in before', [there], lines(false, true, 0, 1), 1);
	say('a word beside', [there], type('G10', 'x'), 1);
	say('other cells cut to a place beside', [there], cut('A20:B21', 'H10:I11'), 1);
	say('other cells cut on the other sheet, same addresses', [there], cut('E10:F11', 'H20:I21', 1), 1, first);
}
round('a part of them moved on', [there], cut('E10:E11', 'H20:H21'), 0);
round('a part of them moved on to another sheet', [there], cut('E10:E11', 'H20:H21', 0, 1), 0);
round('one cell cut over a part', [there], cut('A20', 'E10'), 0);
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
