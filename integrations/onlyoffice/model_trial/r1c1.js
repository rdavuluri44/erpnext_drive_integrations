// Rows, cells and their undo while one person's page shows R1C1: the texts that are kept stay in the A1 style, as on the page of the other one. node r1c1.js TREE (P61, OFFICE-28)
const T = require('./pages.js')(process.argv[2]);
let wrong = 0;
const mode = (p, on) => {
	const X = [p.S.X, p.S.A, p.S.C].find(o => o && 'g_R1C1Mode' in o);
	X.g_ActiveCell = new p.S.A.Range(0, 0, 0, 0);
	X.g_R1C1Mode = on;
};
const see = p => {
	const names = [], s = p.S.sheets[0];
	p.S.wb.dependencyFormulas._foreachDefName(d => names.push(d.name + ' ' + d.ref));
	const cells = ['H1', 'H2', 'H3'].map(c => s.getRange2(c).getFormula());
	return [cells.join(' '), Object.values(s.aConditionalFormattingRules).map(r => r.ranges.map(x => x.getName()).join() + ' ' + r.aRuleElements[0].Text).sort().join(' '), names.join(' ')].join(' | ');
};
const box = (p, r1, c1, r2, c2) => new p.S.A.Range(c1, r1, c2, r2);
const steps = {
	'rows put in': s => s.insertRowsBefore(0, 2),
	'rows deleted': s => s.removeRows(1, 2),
	'a column put in': s => s.insertColsBefore(1, 1),
	'the cell deleted': s => s.removeRows(4, 4),
	'the cell cut': (s, p) => s._moveRange(box(p, 4, 2, 4, 2), box(p, 8, 0, 8, 0), false, s),
	'the area cut': (s, p) => s._moveRange(box(p, 4, 2, 7, 2), box(p, 14, 6, 17, 6), false, s),
	'the rule cut': (s, p) => s._moveRange(box(p, 18, 5, 21, 5), box(p, 24, 1, 27, 1), false, s),
};
for (const [what, step] of Object.entries(steps)) {
	const run = on => {
		const [A, B] = [0, 1].map(() => {
			const p = T.make(), s = p.S.sheets[0];
			s.getRange2('C5').setValue('1');
			s.getRange2('H1').setValue('=C5*2');
			s.getRange2('H2').setValue('=SUM($C$5:$C$8)');
			p.S.rule(s, 'F20', '$C$5>0');
			p.S.rule(s, 'B15:B18', '$C15="go"');
			p.S.wb.dependencyFormulas.addDefName('Limit', 'Sheet1!$C$5', null);
			p.S.start();
			return p;
		});
		const start = see(B), out = [];
		mode(B, on);
		A.get(B.act(() => step(B.S.sheets[0], B)));
		mode(B, false);
		out.push(see(B), see(A));
		mode(B, on);
		const undone = B.undo();
		mode(B, false);
		A.get(undone);
		out.push(undone.length ? 'undone' : 'refused', see(B), see(A));
		if (out[0] !== out[1] || out[3] !== out[4] || out[3] !== (undone.length ? start : out[0])) {
			++wrong;
			console.log('WRONG', what, on ? 'in R1C1' : 'in A1', '\n   was', start, '\n  ', out.join('\n   '));
		}
		return out.join('\n');
	};
	try {
		const a1 = run(false), r1c1 = run(true);
		if (a1 !== r1c1) ++wrong;
		console.log(a1 === r1c1 ? 'ok   ' : 'WRONG', what, a1.includes('\nrefused') ? '(undo refused)' : '', a1 === r1c1 ? '' : ': not the same in both styles');
	} catch (e) {
		++wrong;
		console.log('threw', what, String(e.stack).slice(0, 500));
	}
}
console.log(wrong ? wrong + ' wrong' : 'all right');
process.exit(wrong ? 1 : 0);
