// A colleague's step throws on the copy while an undo is worked out: the undo is refused, and what is typed next is still recorded and sent (P61, OFFICE-24)
// node throws.js SDKJS
const T = require('./pages.js')(process.argv[2]);
let bad = 0;
for (const what of ['nothing', 'switched off', 'in a transaction', 'local', 'all three']) {
	const [A, B] = [0, 1].map(T.make), {C, X} = B.S, H = C.History;
	for (const p of [A, B]) p.S.start();
	const type = (p, cell, text) => p.act(() => p.S.sheets[0].getRange2(cell).setValue(text));
	A.get(type(B, 'B20', '=C5+1'));
	A.get(B.act(() => T.line(B, {row: true, add: false, at: 19, n: 1})));
	B.get(A.act(() => T.line(A, {row: true, add: true, at: 2, n: 1})));
	const G = B.S.wb.dependencyFormulas, say = () => [H.TurnOffHistory, H.Transaction, !!H.LocalChange, G.lockCounter].join(), before = say();
	// the change of the colleague, as this page repeats it on the copy
	const own = X.g_oUndoRedoWorksheet, redo = own.Redo;
	let thrown = 0;
	if (what !== 'nothing') own.Redo = function () {
		thrown++;
		if (/off|three/.test(what)) H.TurnOff();
		if (/transaction|three/.test(what)) H.StartTransaction();
		if (/local|three/.test(what)) H.LocalChange = true;
		throw new Error('made up');
	};
	const u = B.undo();
	own.Redo = redo;
	const after = say();
	const sent = type(B, 'A1', 'typed'), ok = after === before && sent.length > 0 && (what === 'nothing' ? u.length > 0 : thrown > 0 && !u.length);
	if (!ok) bad++;
	console.log(ok ? 'right' : 'WRONG', '|', what, '| thrown', thrown, '| undo', u.length ? 'done' : 'refused', '| counters', before, '->', after, '| changes sent for the word typed next:', sent.length);
}
console.log(bad, 'wrong');
process.exit(bad ? 1 : 0);
