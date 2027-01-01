// One or two deletions of rows, all undone, and a coloured rule in two parts: the first deletion takes all cells of one part (P61). node twice.js TREE
const T = require('./pages.js')(process.argv[2]);
const see = p => Object.values(p.S.sheets[0].aConditionalFormattingRules || {}).map(r => r.ranges.map(x => x.getName()).join() + ' ' + r.aRuleElements[0].Text).join(' ; ');
let wrong = 0;
for (const [name, where, text, one, two, sheet2] of [
	['rows 18:19 out, rows 1:4 out', ['L10:L15', 'L18:L19'], '$D$3:$D13', {at: 17, n: 2}, {at: 0, n: 4}, 0],
	['the same, fixed formula', ['L10:L15', 'L18:L19'], '$A$1>0', {at: 17, n: 2}, {at: 0, n: 4}, 0],
	['the same, second below', ['L10:L15', 'L18:L19'], '$A$1>0', {at: 17, n: 2}, {at: 30, n: 4}, 0],
	['the same, second on the other sheet', ['L10:L15', 'L18:L19'], '$A$1>0', {at: 17, n: 2}, {at: 4, n: 4}, 1],
	['the other sheet, formula looks there', ['K14:K15', 'K6:M11'], 'Sheet2!C9', {at: 12, n: 5}, {at: 4, n: 4}, 1],
	['only the first', ['L10:L15', 'L18:L19'], '$A$1>0', {at: 17, n: 2}, null, 0]]) {
	const [A, B] = [T.make(), T.make()];
	for (const p of [A, B]) {
		const {X, A: a, sheets: [s]} = p.S, v = new X.CConditionalFormattingRule(), f = new X.CFormulaCF();
		v.ranges = where.map(p.S.at); f.Text = text; v.type = a.ECfType.expression; v.aRuleElements.push(f); v.id = 'r'; s.addCFRule(v);
		p.S.start();
	}
	const out = [see(B)];
	A.get(B.act(() => T.line(B, {row: true, add: false, ...one})));
	out.push(see(B));
	if (two) { A.get(B.act(() => T.line(B, {row: true, add: false, ...two}, sheet2))); out.push(see(B)); }
	for (let i = 0; i < (two ? 2 : 1); i++) {
		const n = B.S.C.CollaborativeEditing.CoHistory.Changes.length, u = B.undo();
		A.get(u);
		out.push((u.length ? '' : 'REFUSED ') + see(B) + ' [' + B.S.C.CollaborativeEditing.CoHistory.Changes.slice(n).map(c => c.nActionType + (c.oData && c.oData.to && c.oData.to.map ? '(' + c.oData.to.map(r => 'r' + (r.r1 + 1) + '-' + (r.r2 + 1)) + ')' : c.oData && c.oData.from != null && c.oData.from.toFixed ? '(' + (c.oData.from + 1) + '-' + (c.oData.to + 1) + ')' : '')).join(' ') + ']');
	}
	if (see(B) !== out[0] || see(A) !== out[0]) wrong++;
	console.log((see(B) === out[0] && see(A) === out[0] ? 'right ' : 'WRONG ') + name + '\n    ' + out.join('\n    '));
}
console.log(wrong ? wrong + ' WRONG' : 'all right');
process.exit(wrong ? 1 : 0);
